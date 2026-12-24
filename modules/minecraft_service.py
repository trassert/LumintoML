"""Minecraft profiles, versions, installation and launching."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING

import minecraft_launcher_lib as mcl

from modules import config
from modules.content import ContentManager
from modules.export import ExportService
from modules.modrinth import ModrinthService

if TYPE_CHECKING:
    from modules.settings import Settings


class ProfileService:
    """Profile directories and their local metadata."""

    def __init__(self, root: Path):
        self.root = root

    def all(self) -> list[str]:
        """Return profile directory names."""
        if not self.root.exists():
            return []
        marker = config.cfg.files.profile_marker
        return sorted(
            path.name
            for path in self.root.iterdir()
            if path.is_dir() and (path / marker).exists()
        )

    def directory(self, name: str) -> Path:
        """Return the directory of a profile."""
        return self.root / name

    def valid_name(self, name: str, current: str | None = None) -> bool:
        """Return whether a profile name is safe and unused."""
        if not name or name in {".", ".."} or any(c in name for c in "/\\"):
            return False
        return name == current or name not in self.all()

    def unique_name(self, base: str) -> str:
        """Return a safe profile name that is not taken yet."""
        name = base.strip() or config.cfg.offline.default_username
        candidate = name
        counter = 2
        while candidate in self.all():
            candidate = f"{name} ({counter})"
            counter += 1
        return candidate

    def create(self, name: str) -> Path:
        """Create a profile directory with its marker file."""
        path = self.directory(name)
        path.mkdir(parents=True, exist_ok=True)
        (path / config.cfg.files.profile_marker).touch()
        return path

    def delete(self, name: str) -> None:
        """Delete a profile directory and all its contents."""
        path = self.directory(name)
        if path.exists():
            shutil.rmtree(path)

    def rename(self, old_name: str, new_name: str) -> Path:
        """Rename a profile directory."""
        old_path = self.directory(old_name)
        new_path = self.directory(new_name)
        if old_path.exists():
            old_path.rename(new_path)
        return new_path

    def icon(self, name: str) -> Path | None:
        """Return the profile icon path if it exists."""
        path = self.directory(name) / config.cfg.files.profile_icon
        return path if path.exists() else None

    def set_icon(self, name: str, data: bytes) -> None:
        """Save a profile icon."""
        self.directory(name).joinpath(
            config.cfg.files.profile_icon
        ).write_bytes(data)

    def _meta_path(self, profile: str) -> Path:
        """Return the metadata path of a profile."""
        return self.directory(profile) / config.cfg.files.loader_meta

    def _meta(self, profile: str | None) -> dict:
        """Read the metadata of a profile."""
        if not profile:
            return {}
        path = self._meta_path(profile)
        if not path.exists():
            return {}
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _set_meta(self, profile: str | None, key: str, value: object) -> None:
        """Save one metadata field of a profile."""
        if not profile:
            return
        data = self._meta(profile)
        data[key] = value
        self._meta_path(profile).write_text(json.dumps(data), encoding="utf-8")

    def loader(self, profile: str | None) -> str:
        """Return the saved loader of a profile."""
        return self._meta(profile).get(
            config.cfg.minecraft.loader_key, config.cfg.loaders.vanilla
        )

    def set_loader(self, profile: str | None, loader: str) -> None:
        """Save the loader of a profile."""
        self._set_meta(profile, config.cfg.minecraft.loader_key, loader)

    def version(self, profile: str | None) -> str | None:
        """Return the saved Minecraft version of a profile."""
        return self._meta(profile).get(config.cfg.minecraft.profile_version_key)

    def set_version(self, profile: str | None, version: str) -> None:
        """Save the Minecraft version of a profile."""
        self._set_meta(
            profile, config.cfg.minecraft.profile_version_key, version
        )


class MinecraftService:
    """Profiles, versions and mod loaders."""

    def __init__(self, root: Path, settings: Settings | None = None):
        self.modrinth = ModrinthService()
        self.profiles = ProfileService(root)
        self.content = ContentManager(self.profiles, self.modrinth)
        self.exports = ExportService(self)
        self.settings = settings
        self._installed_cache: dict = {}
        self._versions_cache: dict[str, list[str]] = {}
        self._release_versions_cache: list[str] | None = None
        self._versions_lock = threading.Lock()

    @classmethod
    def default_root(cls) -> Path:
        """Return the default Minecraft launcher directory."""
        return Path(mcl.utils.get_minecraft_directory())

    def installed(self, profile: str | None) -> set[str]:
        """Return installed version IDs for a profile with an mtime cache."""
        if not profile:
            return set()
        directory = self.profiles.directory(profile)
        versions_dir = directory / config.cfg.files.versions_dir
        if not versions_dir.exists():
            return set()
        cache_key = (profile, versions_dir.stat().st_mtime)
        if self._installed_cache.get("key") == cache_key:
            return self._installed_cache["data"]
        result = {
            version["id"]
            for version in mcl.utils.get_installed_versions(str(directory))
        }
        self._installed_cache = {"key": cache_key, "data": result}
        return result

    def versions_for(self, loader: str) -> list[str]:
        """Return cached release versions available for a loader."""
        with self._versions_lock:
            if loader in self._versions_cache:
                return self._versions_cache[loader]
            with ThreadPoolExecutor(
                max_workers=config.cfg.content.versions_workers
            ) as executor:
                releases_future = executor.submit(self._release_versions)
                supported_future = (
                    None
                    if loader == config.cfg.loaders.vanilla
                    else executor.submit(
                        mcl.mod_loader.get_mod_loader(
                            loader
                        ).get_minecraft_versions,
                        True,
                    )
                )
                releases = releases_future.result()
                if supported_future is None:
                    versions = releases
                else:
                    supported = supported_future.result()
                    versions = [
                        version for version in releases if version in supported
                    ]
            self._versions_cache[loader] = versions
            return versions

    def _release_versions(self) -> list[str]:
        """Return release versions from the launcher manifest."""
        if self._release_versions_cache is None:
            release_type = config.cfg.minecraft.release_type
            self._release_versions_cache = [
                version["id"]
                for version in mcl.utils.get_version_list()
                if version.get("type") == release_type
            ]
        return self._release_versions_cache

    def _matches_loader(self, loader: str, version_id: str) -> bool:
        """Return whether a version ID belongs to the given loader."""
        version_id = version_id.lower()
        if loader == config.cfg.loaders.forge and (
            config.cfg.loaders.neoforge in version_id
        ):
            return False
        return f"{loader}-" in version_id

    def resolve(
        self, profile: str | None, loader: str, version: str
    ) -> tuple[str, str]:
        """Resolve install ID and loader version, preferring an installed loader."""
        if loader == config.cfg.loaders.vanilla:
            return version, version
        mod_loader = mcl.mod_loader.get_mod_loader(loader)
        if profile:
            directory = self.profiles.directory(profile)
            for installed in mcl.utils.get_installed_versions(str(directory)):
                install_id = installed["id"]
                if install_id == version or not self._matches_loader(
                    loader, install_id
                ):
                    continue
                meta_path = (
                    directory
                    / config.cfg.files.versions_dir
                    / install_id
                    / f"{install_id}{config.cfg.minecraft.version_meta_suffix}"
                )
                try:
                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                game_version = meta.get(config.cfg.minecraft.game_version_key)
                inherits_from = meta.get(config.cfg.minecraft.inherits_from_key)
                if version in (game_version, inherits_from):
                    return (
                        install_id,
                        meta.get(config.cfg.minecraft.loader_key)
                        or mod_loader.get_latest_loader_version(version),
                    )
        fallback = mod_loader.get_latest_loader_version(version)
        return mod_loader.get_installed_version(version, fallback), fallback

    def java_executable(self, directory: Path, version: str) -> str:
        """Resolve Java from the version runtime, falling back to the system."""
        meta_path = (
            directory
            / config.cfg.files.versions_dir
            / version
            / f"{version}{config.cfg.minecraft.version_meta_suffix}"
        )
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            meta = {}
        java_version = meta.get(config.cfg.minecraft.java_version_key) or {}
        component = java_version.get(config.cfg.minecraft.java_component_key)
        if component:
            path = mcl.runtime.get_executable_path(component, str(directory))
            if path:
                return path
        return mcl.utils.get_java_executable()

    def install(
        self,
        profile: str,
        version: str,
        loader: str,
        loader_version: str,
        callback: dict,
    ) -> str:
        """Install Minecraft or a mod loader for a profile."""
        directory_path = self.profiles.directory(profile)
        directory = str(directory_path)
        if loader == config.cfg.loaders.vanilla:
            mcl.install.install_minecraft_version(
                version, directory, callback=callback
            )
            return version
        mcl.install.install_minecraft_version(
            version, directory, callback=callback
        )
        java = self.java_executable(directory_path, version)
        return mcl.mod_loader.get_mod_loader(loader).install(
            version,
            directory,
            loader_version=loader_version,
            callback=callback,
            java=java,
        )

    def _update_options_resourcepacks(self, profile: str) -> None:
        """Sync launcher resource pack toggles into the game selection."""
        options_file = (
            self.profiles.directory(profile) / config.cfg.files.options_file
        )
        if not options_file.exists():
            return
        disabled_ext = config.cfg.files.disabled_ext
        prefix = config.cfg.minecraft.options_pack_prefix
        enabled: set[str] = set()
        disabled: set[str] = set()
        for pack in self.content.resourcepacks(profile):
            filename = pack["filename"]
            if filename.endswith(disabled_ext):
                disabled.add(prefix + filename.removesuffix(disabled_ext))
            else:
                enabled.add(prefix + filename)
        key = config.cfg.minecraft.options_resourcepacks
        lines = options_file.read_text(encoding="utf-8").splitlines()
        selected: list[str] = []
        index: int | None = None
        for position, existing in enumerate(lines):
            if existing.startswith(key):
                index = position
                try:
                    selected = json.loads(existing[len(key) :])
                except json.JSONDecodeError:
                    selected = []
                if not isinstance(selected, list):
                    selected = []
                break
        merged = [pack for pack in selected if pack not in disabled]
        merged.extend(pack for pack in sorted(enabled) if pack not in merged)
        line = key + json.dumps(merged)
        if index is not None and line == lines[index]:
            return
        if index is None and not merged:
            return
        if index is not None:
            lines[index] = line
        else:
            lines.append(line)
        options_file.write_text("\n".join(lines), encoding="utf-8")

    def _jvm_arguments(self) -> list[str]:
        """Return extra JVM arguments from launcher settings."""
        if not self.settings or not self.settings.get(
            config.cfg.settings.java_ipv6_key
        ):
            return []
        return [
            config.cfg.java.prefer_ipv4_stack_arg,
            config.cfg.java.prefer_ipv6_addresses_arg,
        ]

    @staticmethod
    def _hidden_console() -> dict:
        """Return options that keep the Windows console hidden on launch."""
        if sys.platform != "win32":
            return {}
        return {
            "creationflags": subprocess.CREATE_NO_WINDOW,
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }

    def launch(self, profile: str, install_id: str, user: dict) -> None:
        """Launch Minecraft."""
        self._update_options_resourcepacks(profile)
        options = {
            "username": user["name"],
            "uuid": user.get("uuid", config.cfg.offline.uuid),
            "token": user.get("token", config.cfg.offline.token),
            "jvmArguments": self._jvm_arguments(),
        }
        directory = self.profiles.directory(profile)
        command = mcl.command.get_minecraft_command(
            install_id, str(directory), options
        )
        subprocess.run(
            command, check=False, cwd=directory, **self._hidden_console()
        )
