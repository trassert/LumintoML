"""Offline accounts, profiles, versions and mod loaders."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import minecraft_launcher_lib as mcl

from modules import config


class UserManager:
    """Offline accounts, stored next to the instances."""

    def __init__(self, path: Path):
        self.path = path
        self.users: list[dict] = []
        self.active = ""
        self._load()

    def _load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.users = data.get("users") or []
            self.active = data.get("active", "")
        except (OSError, ValueError):
            pass
        if not self.users:
            self.users = [{"name": config.cfg.get("username") or config.cfg.offline.default_username}]
        if self.active not in self.names():
            self.active = self.users[0]["name"]

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                json.dumps({"active": self.active, "users": self.users}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass

    def names(self) -> list[str]:
        return [user["name"] for user in self.users]

    def current(self) -> dict:
        return next((u for u in self.users if u["name"] == self.active), self.users[0])

    def select(self, name: str) -> None:
        self.active = name
        self.save()

    def add(self, name: str) -> None:
        self.users.append({"name": name})
        self.active = name
        self.save()

    def remove(self, name: str) -> None:
        self.users = [u for u in self.users if u["name"] != name] or [{"name": config.cfg.offline.default_username}]
        if self.active not in self.names():
            self.active = self.users[0]["name"]
        self.save()


class MinecraftService:
    """Profiles, versions and mod loaders."""

    def __init__(self, root: Path):
        self.root = root
        self._releases: list[str] | None = None
        self._supported: dict[str, list[str]] = {}

    @staticmethod
    def default_root() -> Path:
        configured = config.cfg.get("minecraft_directory")
        return Path(configured) if configured else Path(mcl.utils.get_minecraft_directory())

    def directory_for(self, profile: str) -> Path:
        return self.root / profile

    def profiles(self) -> list[str]:
        if not self.root.is_dir():
            return []
        return sorted(p.name for p in self.root.iterdir() if (p / config.cfg.files.profile_marker).is_file())

    def create_profile(self, name: str) -> None:
        directory = self.directory_for(name)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / config.cfg.files.profile_marker).touch()

    def installed(self, profile: str) -> set[str]:
        try:
            versions = mcl.utils.get_installed_versions(str(self.directory_for(profile)))
        except OSError:
            return set()
        return {version["id"] for version in versions}

    def releases(self) -> list[str]:
        if self._releases is None:
            releases = [v for v in mcl.utils.get_version_list() if v["type"] == "release"]
            releases.sort(key=lambda v: v["releaseTime"], reverse=True)
            self._releases = [v["id"] for v in releases]
        return self._releases

    def versions_for(self, loader: str) -> list[str]:
        """Minecraft versions the loader supports, newest first."""
        releases = self.releases()
        if loader == config.cfg.loaders.vanilla:
            return releases
        if loader not in self._supported:
            supported = set(mcl.mod_loader.get_mod_loader(loader).get_minecraft_versions(True))
            self._supported[loader] = [v for v in releases if v in supported]
        return self._supported[loader]

    def resolve(self, loader: str, version: str) -> tuple[str, str | None]:
        """Return (install id, latest loader version) for the selection."""
        if loader == config.cfg.loaders.vanilla:
            return version, None
        mod_loader = mcl.mod_loader.get_mod_loader(loader)
        loader_version = mod_loader.get_latest_loader_version(version)
        return mod_loader.get_installed_version(version, loader_version), loader_version

    def install(self, profile: str, version: str, loader: str, loader_version: str | None, callback: dict) -> str:
        directory = self.directory_for(profile)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / config.cfg.files.profile_marker).touch()
        if loader == config.cfg.loaders.vanilla:
            mcl.install.install_minecraft_version(version, str(directory), callback=callback)
            return version
        return mcl.mod_loader.get_mod_loader(loader).install(
            version, str(directory), loader_version=loader_version, callback=callback
        )

    def launch(self, profile: str, install_id: str, user: dict) -> None:
        options = {
            "username": user["name"],
            "uuid": user.get("uuid") or config.cfg.offline.uuid,
            "token": user.get("token") or config.cfg.offline.token,
        }
        directory = self.directory_for(profile)
        command = mcl.command.get_minecraft_command(install_id, str(directory), options)
        subprocess.run(command, check=False, cwd=directory)

    def mods_for(self, profile: str | None) -> list[tuple[str, bool]]:
        """Return list of (filename, enabled) for the profile mods folder."""
        if not profile:
            return []
        mods_dir = self.directory_for(profile) / config.cfg.files.mods_dir
        if not mods_dir.is_dir():
            return []
        result = []
        for p in mods_dir.iterdir():
            if p.name.endswith(config.cfg.files.mod_ext):
                result.append((p.name, True))
            elif p.name.endswith(config.cfg.files.disabled_ext):
                result.append((p.name, False))
        result.sort(key=lambda x: x[0].lower())
        return result

    def toggle_mod(self, profile: str, filename: str) -> None:
        """Toggle a mod file between enabled (.jar) and disabled (.disabled)."""
        mods_dir = self.directory_for(profile) / config.cfg.files.mods_dir
        path = mods_dir / filename
        if path.name.endswith(config.cfg.files.disabled_ext):
            target = mods_dir / path.name.removesuffix(config.cfg.files.disabled_ext)
            path.rename(target)
        elif path.name.endswith(config.cfg.files.mod_ext):
            target = mods_dir / f"{path.name}{config.cfg.files.disabled_ext}"
            path.rename(target)
