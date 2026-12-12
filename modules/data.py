"""Offline accounts, profiles, versions and mod loaders."""

from __future__ import annotations

import json
import subprocess
import uuid
from pathlib import Path
from typing import TYPE_CHECKING

import minecraft_launcher_lib as mcl

from modules import config
from modules.modrinth import ModrinthService
from modules.utils_mod import (
    extract_mod_metadata,
    extract_resourcepack_metadata,
)

if TYPE_CHECKING:
    from modules.settings import Settings


class UserManager:
    """Manage offline accounts in the shared settings store."""

    def __init__(self, settings: Settings):
        self.settings = settings
        data = settings.get("users") or {}
        self.users: list[dict] = data.get("users", [])
        self.active: str | None = data.get("active")
        if not self.users:
            self.add(config.cfg.offline.default_username)

    def save(self) -> None:
        """Save account configuration to the shared settings store."""
        self.settings.set("users", {"active": self.active, "users": self.users})

    def current(self) -> dict:
        """Return active user account dict."""
        for u in self.users:
            if u["name"] == self.active:
                return u
        return self.users[0]

    def names(self) -> list[str]:
        """Return list of registered user names."""
        return [u["name"] for u in self.users]

    def select(self, name: str) -> None:
        """Select active account by name."""
        if name in self.names():
            self.active = name
            self.save()

    def add(self, name: str) -> None:
        """Add a new offline account and select it."""
        if name and name not in self.names():
            user = {
                "name": name,
                "uuid": str(uuid.uuid4()),
                "token": config.cfg.offline.token,
            }
            self.users.append(user)
            self.active = name
            self.save()

    def remove(self, name: str) -> None:
        """Remove account by name."""
        self.users = [u for u in self.users if u["name"] != name]
        if self.active == name:
            self.active = self.users[0]["name"] if self.users else None
        self.save()


class MinecraftService:
    """Profiles, versions and mod loaders."""

    def __init__(self, root: Path):
        self.root = root
        self._mods_cache: dict = {}
        self._resourcepacks_cache: dict = {}
        self._installed_cache: dict = {}
        self.modrinth = ModrinthService()

    @classmethod
    def default_root(cls) -> Path:
        """Return default Minecraft launcher directory."""
        return Path(mcl.utils.get_minecraft_directory())

    def profiles(self) -> list[str]:
        """Return list of available profile directory names."""
        if not self.root.exists():
            return []
        return sorted(
            [
                p.name
                for p in self.root.iterdir()
                if p.is_dir() and (p / config.cfg.files.profile_marker).exists()
            ]
        )

    def directory_for(self, name: str) -> Path:
        """Return directory path for the given profile name."""
        return self.root / name

    def create_profile(self, name: str) -> Path:
        """Create a new profile directory with marker file."""
        path = self.directory_for(name)
        path.mkdir(parents=True, exist_ok=True)
        (path / config.cfg.files.profile_marker).touch()
        return path

    def delete_profile(self, name: str) -> None:
        """Delete a profile directory and all its contents."""
        path = self.directory_for(name)
        if path.exists():
            import shutil

            shutil.rmtree(path)

    def rename_profile(self, old_name: str, new_name: str) -> Path:
        """Rename a profile directory."""
        old_path = self.directory_for(old_name)
        new_path = self.directory_for(new_name)
        if old_path.exists():
            old_path.rename(new_path)
        return new_path

    def get_profile_icon(self, name: str) -> Path | None:
        """Return path to profile icon if exists."""
        icon_path = self.directory_for(name) / config.cfg.files.profile_icon
        return icon_path if icon_path.exists() else None

    def set_profile_icon(self, name: str, icon_data: bytes) -> None:
        """Save profile icon."""
        icon_path = self.directory_for(name) / config.cfg.files.profile_icon
        icon_path.write_bytes(icon_data)

    def get_profile_loader(self, profile: str | None) -> str:
        """Return saved loader for profile or default vanilla."""
        if not profile:
            return config.cfg.loaders.vanilla
        meta_file = self.directory_for(profile) / "loader.json"
        if meta_file.exists():
            try:
                with meta_file.open("r", encoding="utf-8") as f:
                    return json.load(f).get(
                        "loader", config.cfg.loaders.vanilla
                    )
            except Exception:
                pass
        return config.cfg.loaders.vanilla

    def set_profile_loader(self, profile: str | None, loader: str) -> None:
        """Save loader for profile."""
        if not profile:
            return
        meta_file = self.directory_for(profile) / "loader.json"
        with meta_file.open("w", encoding="utf-8") as f:
            json.dump({"loader": loader}, f)

    def installed(self, profile: str | None) -> set[str]:
        """Return set of installed version IDs for profile with mtime cache."""
        if not profile:
            return set()
        versions_dir = self.directory_for(profile) / "versions"
        if not versions_dir.exists():
            return set()
        mtime = versions_dir.stat().st_mtime
        cache_key = (profile, mtime)
        if self._installed_cache.get("key") == cache_key:
            return self._installed_cache["data"]
        res = {
            v["id"]
            for v in mcl.utils.get_installed_versions(
                str(self.directory_for(profile))
            )
        }
        self._installed_cache = {"key": cache_key, "data": res}
        return res

    @staticmethod
    def versions_for(loader: str) -> list[str]:
        """Return release versions available for loader."""
        if loader == config.cfg.loaders.vanilla:
            return [
                v["id"]
                for v in mcl.utils.get_version_list()
                if v.get("type") == "release"
            ]
        supported = set(
            mcl.mod_loader.get_mod_loader(loader).get_minecraft_versions(True)
        )
        return [
            v["id"]
            for v in mcl.utils.get_version_list()
            if v.get("type") == "release" and v["id"] in supported
        ]

    def resolve(
        self, profile: str | None, loader: str, version: str
    ) -> tuple[str, str]:
        """Resolve install ID and loader version, preferring an installed loader."""
        if loader == config.cfg.loaders.vanilla:
            return version, version
        mod_loader = mcl.mod_loader.get_mod_loader(loader)
        for v in mcl.utils.get_installed_versions(self.directory_for(profile)):
            if v["id"] == version:
                continue
            try:
                meta = json.loads(
                    (
                        self.directory_for(profile)
                        / "versions"
                        / v["id"]
                        / f"{v['id']}.json"
                    ).read_text(encoding="utf-8")
                )
            except Exception:
                continue
            if (
                meta.get("gameVersion") == version
                or meta.get("inheritsFrom") == version
            ) and loader in v["id"].lower():
                return (
                    v["id"],
                    meta.get("loader")
                    or mod_loader.get_latest_loader_version(version),
                )
        fallback = mod_loader.get_latest_loader_version(version)
        return mod_loader.get_installed_version(version, fallback), fallback

    def install(
        self,
        profile: str,
        version: str,
        loader: str,
        loader_version: str,
        callback: dict,
    ) -> str:
        """Install Minecraft or mod loader for profile."""
        directory = str(self.directory_for(profile))
        if loader == config.cfg.loaders.vanilla:
            mcl.install.install_minecraft_version(
                version, directory, callback=callback
            )
            return version
        return mcl.mod_loader.get_mod_loader(loader).install(
            version,
            directory,
            loader_version=loader_version,
            callback=callback,
        )

    def _update_options_resourcepacks(self, profile: str) -> None:
        """Update options.txt in the profile with currently enabled resource packs."""
        options_file = self.directory_for(profile) / "options.txt"
        if not options_file.exists():
            return

        resourcepacks = self.resourcepacks_for(profile)
        enabled_packs = [
            f"file/{rp['filename']}" for rp in resourcepacks if rp["enabled"]
        ]
        enabled_str = (
            f"resourcePacks:[{','.join(map(json.dumps, enabled_packs))}]"
        )

        lines = options_file.read_text(encoding="utf-8").splitlines()
        new_lines = []
        found = False
        for line in lines:
            if line.startswith("resourcePacks:"):
                new_lines.append(enabled_str)
                found = True
            else:
                new_lines.append(line)
        if not found:
            new_lines.append(enabled_str)

        options_file.write_text("\n".join(new_lines), encoding="utf-8")

    def launch(self, profile: str, install_id: str, user: dict) -> None:
        """Launch Minecraft instance."""
        self._update_options_resourcepacks(profile)
        options = {
            "username": user["name"],
            "uuid": user.get("uuid", config.cfg.offline.uuid),
            "token": user.get("token", config.cfg.offline.token),
        }
        directory = self.directory_for(profile)
        command = mcl.command.get_minecraft_command(
            install_id, str(directory), options
        )
        subprocess.run(command, check=False, cwd=directory)

    def mods_for(self, profile: str | None) -> list[dict]:
        """Return list of mod info dicts cached by directory modification time."""
        if not profile:
            return []
        mods_dir = self.directory_for(profile) / config.cfg.files.mods_dir
        if not mods_dir.is_dir():
            return []
        mtime = mods_dir.stat().st_mtime
        cache_key = (profile, mtime)
        if self._mods_cache.get("key") == cache_key:
            return self._mods_cache["data"]
        result = []
        for p in mods_dir.iterdir():
            enabled = p.name.endswith(config.cfg.files.mod_ext)
            if enabled or p.name.endswith(config.cfg.files.disabled_ext):
                title, icon_bytes = extract_mod_metadata(p)
                result.append(
                    {
                        "filename": p.name,
                        "title": title,
                        "enabled": enabled,
                        "icon_bytes": icon_bytes,
                    }
                )
        result.sort(key=lambda x: x["title"].lower())
        self._mods_cache = {"key": cache_key, "data": result}
        return result

    def toggle_mod(self, profile: str, filename: str) -> None:
        """Toggle a mod file between enabled (.jar) and disabled (.disabled)."""
        mods_dir = self.directory_for(profile) / config.cfg.files.mods_dir
        path = mods_dir / filename
        if path.name.endswith(config.cfg.files.disabled_ext):
            target = mods_dir / path.name.removesuffix(
                config.cfg.files.disabled_ext
            )
            path.rename(target)
        elif path.name.endswith(config.cfg.files.mod_ext):
            target = mods_dir / f"{path.name}{config.cfg.files.disabled_ext}"
            path.rename(target)

    def delete_mod(self, profile: str, filename: str) -> None:
        """Delete a mod file from the profile."""
        target = (
            self.directory_for(profile) / config.cfg.files.mods_dir / filename
        )
        if target.exists():
            target.unlink()

    def download_mod(
        self, profile: str, project_id: str, loader: str, version: str
    ) -> Path:
        """Download a mod from Modrinth for profile."""
        mods_dir = self.directory_for(profile) / config.cfg.files.mods_dir
        return self.modrinth.download(project_id, loader, version, mods_dir)

    def download_resourcepack(
        self, profile: str, project_id: str, title: str | None = None
    ) -> Path:
        """Download a resource pack from Modrinth for profile."""
        rp_dir = (
            self.directory_for(profile) / config.cfg.files.resourcepacks_dir
        )
        path = self.modrinth.download(project_id, None, None, rp_dir)
        if title:
            self._set_rp_title(profile, path.name, title)
        return path

    def _rp_index_path(self, profile: str) -> Path:
        """Return path to the resourcepack display-name index."""
        return (
            self.directory_for(profile)
            / config.cfg.files.resourcepacks_dir
            / config.cfg.files.rp_index
        )

    def rp_index(self, profile: str) -> dict:
        """Load the resourcepack display-name index for a profile."""
        path = self._rp_index_path(profile)
        if path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                pass
        return {}

    def _set_rp_title(self, profile: str, filename: str, title: str) -> None:
        """Remember a display name for a resourcepack file."""
        path = self._rp_index_path(profile)
        path.parent.mkdir(parents=True, exist_ok=True)
        index = self.rp_index(profile)
        index[filename] = title
        path.write_text(json.dumps(index, indent=2), encoding="utf-8")

    def resourcepacks_for(self, profile: str | None) -> list[dict]:
        """Return list of resource pack info dicts cached by directory modification time."""
        if not profile:
            return []
        rp_dir = (
            self.directory_for(profile) / config.cfg.files.resourcepacks_dir
        )
        if not rp_dir.is_dir():
            return []
        mtime = rp_dir.stat().st_mtime
        cache_key = (profile, mtime)
        if self._resourcepacks_cache.get("key") == cache_key:
            return self._resourcepacks_cache["data"]
        result = []
        index = self.rp_index(profile)
        disabled_ext = config.cfg.files.disabled_ext
        for p in rp_dir.iterdir():
            enabled = p.name.endswith(config.cfg.files.resourcepack_ext)
            if enabled or p.name.endswith(disabled_ext):
                title, icon_bytes = extract_resourcepack_metadata(p)
                base = p.name.removesuffix(disabled_ext)
                display = index.get(p.name) or index.get(base) or title
                result.append(
                    {
                        "filename": p.name,
                        "title": display,
                        "enabled": enabled,
                        "icon_bytes": icon_bytes,
                    }
                )
        result.sort(key=lambda x: x["title"].lower())
        self._resourcepacks_cache = {"key": cache_key, "data": result}
        return result

    def toggle_resourcepack(self, profile: str, filename: str) -> None:
        """Toggle a resource pack between enabled (.zip) and disabled (.disabled)."""
        rp_dir = (
            self.directory_for(profile) / config.cfg.files.resourcepacks_dir
        )
        path = rp_dir / filename
        if path.name.endswith(config.cfg.files.disabled_ext):
            target = rp_dir / path.name.removesuffix(
                config.cfg.files.disabled_ext
            )
            path.rename(target)
        elif path.name.endswith(config.cfg.files.resourcepack_ext):
            target = rp_dir / f"{path.name}{config.cfg.files.disabled_ext}"
            path.rename(target)

    def delete_resourcepack(self, profile: str, filename: str) -> None:
        """Delete a resource pack file from the profile."""
        target = (
            self.directory_for(profile)
            / config.cfg.files.resourcepacks_dir
            / filename
        )
        if target.exists():
            target.unlink()
        self._forget_rp_title(profile, filename)

    def _forget_rp_title(self, profile: str, filename: str) -> None:
        """Drop a display-name entry from the resourcepack index."""
        path = self._rp_index_path(profile)
        key = filename.removesuffix(config.cfg.files.disabled_ext)
        index = self.rp_index(profile)
        for k in (filename, key):
            index.pop(k, None)
        if index:
            path.write_text(json.dumps(index, indent=2), encoding="utf-8")
        elif path.exists():
            path.unlink()
