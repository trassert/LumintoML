"""Mods and resource packs of a profile."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from modules import config
from modules.utils_mod import (
    extract_mod_metadata,
    extract_resourcepack_metadata,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from modules.minecraft_service import ProfileService
    from modules.modrinth import ModrinthService


class ContentManager:
    """List, toggle, delete and download profile content."""

    def __init__(self, profiles: ProfileService, modrinth: ModrinthService):
        self.profiles = profiles
        self.modrinth = modrinth
        self._cache: dict[str, dict] = {}

    def mods(self, profile: str | None) -> list[dict]:
        """Return mod files of a profile."""
        return self._list(
            profile,
            "mods",
            config.cfg.files.mods_dir,
            config.cfg.files.mod_ext,
            extract_mod_metadata,
        )

    def resourcepacks(self, profile: str | None) -> list[dict]:
        """Return resource pack files of a profile."""
        index = self.rp_index(profile) if profile else {}

        def title(_profile: str, item: Path, fallback: str) -> str:
            base = item.name.removesuffix(config.cfg.files.disabled_ext)
            return index.get(item.name) or index.get(base) or fallback

        return self._list(
            profile,
            "resourcepacks",
            config.cfg.files.resourcepacks_dir,
            config.cfg.files.resourcepack_ext,
            extract_resourcepack_metadata,
            title,
        )

    def _directory(self, profile: str, directory: str) -> Path:
        """Return a content directory of a profile."""
        return self.profiles.directory(profile) / directory

    def _list(
        self,
        profile: str | None,
        cache_name: str,
        directory: str,
        extension: str,
        metadata: Callable[[Path], tuple[str, bytes | None]],
        title: Callable[[str, Path, str], str] | None = None,
    ) -> list[dict]:
        """Return content entries cached by directory modification time."""
        if not profile:
            return []
        path = self._directory(profile, directory)
        if not path.is_dir():
            return []
        cache_key = (profile, path.stat().st_mtime)
        cached = self._cache.get(cache_name)
        if cached and cached["key"] == cache_key:
            return cached["data"]

        disabled_ext = config.cfg.files.disabled_ext
        result = []
        for item in path.iterdir():
            enabled = item.name.endswith(extension)
            if not (enabled or item.name.endswith(disabled_ext)):
                continue
            fallback, icon = metadata(item)
            result.append(
                {
                    "filename": item.name,
                    "title": (
                        title(profile, item, fallback) if title else fallback
                    ),
                    "enabled": enabled,
                    "icon_bytes": icon,
                }
            )
        result.sort(key=lambda item: item["title"].lower())
        self._cache[cache_name] = {"key": cache_key, "data": result}
        return result

    def toggle_mod(self, profile: str, filename: str) -> None:
        """Toggle a mod file between enabled and disabled."""
        self._toggle(
            profile,
            config.cfg.files.mods_dir,
            config.cfg.files.mod_ext,
            filename,
        )

    def toggle_resourcepack(self, profile: str, filename: str) -> None:
        """Toggle a resource pack between enabled and disabled."""
        self._toggle(
            profile,
            config.cfg.files.resourcepacks_dir,
            config.cfg.files.resourcepack_ext,
            filename,
        )

    def _toggle(
        self, profile: str, directory: str, extension: str, filename: str
    ) -> None:
        """Rename a content file to or from the disabled suffix."""
        path = self._directory(profile, directory) / filename
        disabled_ext = config.cfg.files.disabled_ext
        if path.name.endswith(disabled_ext):
            path.rename(path.with_name(path.name.removesuffix(disabled_ext)))
        elif path.name.endswith(extension):
            path.rename(path.with_name(path.name + disabled_ext))

    def delete_mod(self, profile: str, filename: str) -> None:
        """Delete a mod file from the profile."""
        self._delete(profile, config.cfg.files.mods_dir, filename)

    def delete_resourcepack(self, profile: str, filename: str) -> None:
        """Delete a resource pack file and its display name."""
        self._delete(profile, config.cfg.files.resourcepacks_dir, filename)
        self._forget_rp_title(profile, filename)

    def _delete(self, profile: str, directory: str, filename: str) -> None:
        """Delete a content file if it exists."""
        target = self._directory(profile, directory) / filename
        if target.exists():
            target.unlink()

    def download_mod(
        self, profile: str, project_id: str, loader: str, version: str
    ) -> Path:
        """Download a mod from Modrinth for a profile."""
        return self.modrinth.download(
            project_id,
            loader,
            version,
            self._directory(profile, config.cfg.files.mods_dir),
        )

    def download_resourcepack(
        self, profile: str, project_id: str, title: str | None = None
    ) -> Path:
        """Download a resource pack from Modrinth for a profile."""
        path = self.modrinth.download(
            project_id,
            None,
            None,
            self._directory(profile, config.cfg.files.resourcepacks_dir),
        )
        if title:
            self._set_rp_title(profile, path.name, title)
        return path

    def _rp_index_path(self, profile: str) -> Path:
        """Return path to the resource pack display-name index."""
        return (
            self._directory(profile, config.cfg.files.resourcepacks_dir)
            / config.cfg.files.rp_index
        )

    def rp_index(self, profile: str) -> dict:
        """Load the resource pack display-name index for a profile."""
        path = self._rp_index_path(profile)
        if path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                pass
        return {}

    def _write_rp_index(self, path: Path, index: dict) -> None:
        """Persist a resource pack display-name index."""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(index, indent=2), encoding="utf-8")

    def _set_rp_title(self, profile: str, filename: str, title: str) -> None:
        """Remember a display name for a resource pack file."""
        path = self._rp_index_path(profile)
        index = self.rp_index(profile)
        index[filename] = title
        self._write_rp_index(path, index)

    def _forget_rp_title(self, profile: str, filename: str) -> None:
        """Drop a display-name entry from the resource pack index."""
        path = self._rp_index_path(profile)
        key = filename.removesuffix(config.cfg.files.disabled_ext)
        index = self.rp_index(profile)
        for name in (filename, key):
            index.pop(name, None)
        if index:
            self._write_rp_index(path, index)
        elif path.exists():
            path.unlink()
