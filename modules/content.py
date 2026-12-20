"""Mods and resource packs of a profile."""

from __future__ import annotations

import hashlib
import json
import threading
from collections import deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import TYPE_CHECKING

from modules import config, i18n
from modules.modrinth import ModrinthError, ModrinthFileNotFound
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
        self._version_cache: dict[str, list[str]] = {}
        self._index_lock = threading.RLock()

    def mods(self, profile: str | None) -> list[dict]:
        """Return mod files of a profile."""
        return self._list(
            profile,
            config.cfg.content.sections.mods,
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
            config.cfg.content.sections.resourcepacks,
            config.cfg.files.resourcepacks_dir,
            config.cfg.files.resourcepack_ext,
            extract_resourcepack_metadata,
            title,
        )

    def incompatibilities(
        self, profile: str, section: str, game_version: str
    ) -> dict[str, str]:
        """Return files that do not support the selected game version."""
        directory, _, list_items = self._section(section)
        items = list_items(profile)
        workers = max(1, min(config.cfg.content.check_workers, len(items)))
        if not items:
            return {}
        with ThreadPoolExecutor(max_workers=workers) as executor:
            results = executor.map(
                lambda item: self._incompatibility(
                    profile, section, directory, item, game_version
                ),
                items,
            )
            return dict(result for result in results if result)

    def _incompatibility(
        self,
        profile: str,
        section: str,
        directory: str,
        item: dict,
        game_version: str,
    ) -> tuple[str, str] | None:
        """Return the closest supported version for one incompatible file."""
        try:
            filename = item["filename"]
            path = self._directory(profile, directory) / filename
            _, version_id, _ = self._resolve_source(
                profile, section, path, filename
            )
            if not version_id:
                return None
            with self._index_lock:
                supported = self._version_cache.get(version_id)
            if supported is None:
                version_data = self.modrinth.version(version_id)
                supported = version_data.get("game_versions") or []
                with self._index_lock:
                    self._version_cache[version_id] = supported
            if not supported or game_version in supported:
                return None
            supported.sort(key=self._version_key)
            current_key = self._version_key(game_version)
            version_keys = [self._version_key(version) for version in supported]
            if current_key > version_keys[-1]:
                compatible = supported[-1]
            elif current_key < version_keys[0]:
                compatible = supported[0]
            else:
                compatible = max(
                    (
                        version
                        for version, version_key in zip(
                            supported, version_keys, strict=True
                        )
                        if version_key < current_key
                    ),
                    key=self._version_key,
                    default=supported[0],
                )
        except Exception:
            return None
        else:
            return filename, compatible

    @staticmethod
    def _version_key(version: str) -> tuple[int, ...]:
        """Convert a dotted game version to a comparable numeric tuple."""
        return tuple(int(part) for part in version.split(".") if part.isdigit())

    def _directory(self, profile: str, directory: str) -> Path:
        """Return a content directory of a profile."""
        return self.profiles.directory(profile) / directory

    def _section(self, section: str) -> tuple[str, str, Callable]:
        """Return directory, extension and lister for a content section."""
        files = config.cfg.files
        if section == config.cfg.content.sections.mods:
            return files.mods_dir, files.mod_ext, self.mods
        return (
            files.resourcepacks_dir,
            files.resourcepack_ext,
            self.resourcepacks,
        )

    def _list(
        self,
        profile: str | None,
        section: str,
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
        cache_key = (section, profile, path.stat().st_mtime)
        cached = self._cache.get(cache_key)
        if cached:
            return cached

        disabled_ext = config.cfg.files.disabled_ext
        sources = self._index(profile).get(section, {})
        result = []
        for item in path.iterdir():
            enabled = item.name.endswith(extension)
            if not (enabled or item.name.endswith(disabled_ext)):
                continue
            fallback, icon = metadata(item)
            source = sources.get(item.name.removesuffix(disabled_ext), {})
            result.append(
                {
                    "filename": item.name,
                    "title": (
                        title(profile, item, fallback) if title else fallback
                    ),
                    "enabled": enabled,
                    "icon_bytes": icon,
                    "project_id": source.get(config.cfg.content.project_key),
                    "version_id": source.get(config.cfg.content.version_key),
                }
            )
        result.sort(key=lambda item: item["title"].lower())
        self._cache[cache_key] = result
        return result

    def _invalidate(self) -> None:
        """Drop cached content listings after a change."""
        self._cache.clear()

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
        self._invalidate()

    def delete_mod(self, profile: str, filename: str) -> None:
        """Delete a mod file from the profile."""
        self._delete(profile, config.cfg.files.mods_dir, filename)
        self._forget_source(profile, config.cfg.content.sections.mods, filename)

    def delete_resourcepack(self, profile: str, filename: str) -> None:
        """Delete a resource pack file and its display name."""
        self._delete(profile, config.cfg.files.resourcepacks_dir, filename)
        self._forget_source(
            profile, config.cfg.content.sections.resourcepacks, filename
        )
        self._forget_rp_title(profile, filename)

    def _delete(self, profile: str, directory: str, filename: str) -> None:
        """Delete a content file if it exists."""
        target = self._directory(profile, directory) / filename
        if target.exists():
            target.unlink()
        self._invalidate()

    def download_mod(
        self,
        profile: str,
        project_id: str,
        loader: str,
        version: str,
        progress: Callable[[int, int], None] | None = None,
    ) -> Path:
        """Download a mod from Modrinth for a profile."""
        path, version_data = self.modrinth.download(
            project_id,
            loader,
            version,
            self._directory(profile, config.cfg.files.mods_dir),
            progress,
        )
        self._record(
            profile,
            config.cfg.content.sections.mods,
            path.name,
            project_id,
            version_data["id"],
            version_data.get("version_number"),
        )
        self._invalidate()
        return path

    def install_mod_version(
        self,
        profile: str,
        project_id: str,
        version_data: dict,
        progress: Callable[[int, int], None] | None = None,
    ) -> Path:
        """Install a specific Modrinth version of a mod into a profile."""
        path = self.modrinth.download_version(
            version_data,
            self._directory(profile, config.cfg.files.mods_dir),
            progress,
        )
        self._record(
            profile,
            config.cfg.content.sections.mods,
            path.name,
            project_id,
            version_data["id"],
            version_data.get("version_number"),
        )
        self._invalidate()
        return path

    def mod_versions(
        self, profile: str, filename: str, loader: str, game_version: str
    ) -> list[dict]:
        """Return compatible Modrinth versions of an installed mod."""
        section = config.cfg.content.sections.mods
        path = self._directory(profile, config.cfg.files.mods_dir) / filename
        project_id, _, _ = self._resolve_source(
            profile, section, path, filename
        )
        if not project_id:
            return []
        return self.modrinth.versions(project_id, loader, game_version)

    def change_mod_version(
        self,
        profile: str,
        filename: str,
        version_data: dict,
        progress: Callable[[int, int], None] | None = None,
    ) -> str | None:
        """Replace an installed mod with a chosen Modrinth version."""
        return self._update(
            profile,
            config.cfg.content.sections.mods,
            config.cfg.files.mods_dir,
            filename,
            version_data=version_data,
            progress=progress,
        )

    def download_resourcepack(
        self, profile: str, project_id: str, title: str | None = None
    ) -> Path:
        """Download a resource pack from Modrinth for a profile."""
        path, version_data = self.modrinth.download(
            project_id,
            None,
            None,
            self._directory(profile, config.cfg.files.resourcepacks_dir),
        )
        self._record(
            profile,
            config.cfg.content.sections.resourcepacks,
            path.name,
            project_id,
            version_data["id"],
            version_data.get("version_number"),
        )
        self._invalidate()
        if title:
            self._set_rp_title(profile, path.name, title)
        return path

    def updates(
        self,
        profile: str,
        section: str,
        loader: str | None = None,
        game_version: str | None = None,
        progress: Callable[[int, int], None] | None = None,
    ) -> list[dict]:
        """Return details of content files with newer compatible versions."""
        directory, _, list_items = self._section(section)
        items = list(list_items(profile))
        total = len(items)
        if progress:
            progress(0, total)
        if not total:
            return []
        results: list[dict | None] = [None] * total
        workers = max(1, min(config.cfg.content.check_workers, total))
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {
                executor.submit(
                    self._check_update,
                    profile,
                    section,
                    directory,
                    item,
                    loader,
                    game_version,
                ): index
                for index, item in enumerate(items)
            }
            for checked, future in enumerate(as_completed(futures), 1):
                results[futures[future]] = future.result()
                if progress:
                    progress(checked, total)
        return [entry for entry in results if entry]

    def _check_update(
        self,
        profile: str,
        section: str,
        directory: str,
        item: dict,
        loader: str | None,
        game_version: str | None,
    ) -> dict | None:
        """Check one content file for a newer compatible version."""
        filename = item["filename"]
        path = self._directory(profile, directory) / filename
        try:
            project_id, version_id, version_number = self._resolve_source(
                profile, section, path, filename
            )
            if not project_id or not version_id:
                return None
            latest = self.modrinth.latest_version(
                project_id, loader, game_version
            )
            if latest["id"] == version_id:
                return None
            old_version = version_number or self._version_number(version_id)
            return {
                "filename": filename,
                "base": filename.removesuffix(config.cfg.files.disabled_ext),
                "title": item["title"],
                "old_version": old_version,
                "new_version": latest.get("version_number", latest["id"]),
                "version_data": latest,
            }
        except (ModrinthError, ModrinthFileNotFound):
            return None

    def _version_number(self, version_id: str | None) -> str:
        """Resolve a human-readable version number for a version ID."""
        if not version_id:
            return i18n.cfg.unknown
        try:
            data = self.modrinth.version(version_id)
        except Exception:
            return version_id
        return data.get("version_number", version_id)

    def missing_dependencies(
        self, profile: str, loader: str, game_version: str
    ) -> list[dict]:
        """Return required Modrinth dependencies missing from a profile."""
        mods = self.mods(profile)
        installed = {
            mod.get("project_id") for mod in mods if mod.get("project_id")
        }
        missing: list[dict] = []
        seen = set(installed)
        queue = deque(
            mod.get("version_id") for mod in mods if mod.get("version_id")
        )
        while queue:
            dependencies = self._dependencies(queue.popleft())
            for dependency in dependencies:
                project_id = dependency.get("project_id")
                if project_id in seen:
                    continue
                version_data = self._dependency_version(
                    dependency, loader, game_version
                )
                if not version_data:
                    continue
                project_id = version_data.get("project_id") or project_id
                seen.add(project_id)
                missing.append(
                    {
                        "project_id": project_id,
                        "title": self._project_title(project_id),
                        "version_data": version_data,
                    }
                )
                queue.append(version_data.get("id"))
        return missing

    def _dependencies(self, version_id: str) -> list[dict]:
        """Return required dependencies of a Modrinth version."""
        try:
            data = self.modrinth.version(version_id)
        except Exception:
            return []
        return [
            dependency
            for dependency in data.get(config.cfg.content.dependencies_key, [])
            if dependency.get(config.cfg.content.dependency_type_key)
            == config.cfg.content.required_dependency
        ]

    def _dependency_version(
        self, dependency: dict, loader: str, game_version: str
    ) -> dict | None:
        """Return a dependency version, preferring the pinned one."""
        version_id = dependency.get(config.cfg.content.version_key)
        try:
            if version_id:
                return self.modrinth.version(version_id)
            project_id = dependency.get(config.cfg.content.project_key)
            if project_id:
                return self.modrinth.latest_version(
                    project_id, loader, game_version
                )
        except Exception:
            return None
        return None

    def _project_title(self, project_id: str) -> str:
        """Return the display title of a Modrinth project."""
        try:
            return self.modrinth.project(project_id).get("title", project_id)
        except Exception:
            return project_id

    def install_dependencies(
        self,
        profile: str,
        entries: list[dict],
        progress: Callable[[int, int], None] | None = None,
    ) -> int:
        """Download the listed missing dependencies and return the count."""
        directory = self._directory(profile, config.cfg.files.mods_dir)
        total = len(entries)
        if progress:
            progress(0, total)
        installed = 0
        for index, entry in enumerate(entries, 1):
            try:
                version_data = entry["version_data"]
                path = self.modrinth.download_version(version_data, directory)
            except Exception:
                continue
            self._record(
                profile,
                config.cfg.content.sections.mods,
                path.name,
                entry["project_id"],
                version_data["id"],
                version_data.get("version_number"),
            )
            installed += 1
            if progress:
                progress(index, total)
        self._invalidate()
        return installed

    def update_entries(
        self,
        profile: str,
        section: str,
        entries: list[dict],
        progress: Callable[[int, int], None] | None = None,
    ) -> int:
        """Update the listed content entries and return the update count."""
        directory, _, _ = self._section(section)
        total = len(entries)
        if progress:
            progress(0, total)
        updated = 0
        for index, entry in enumerate(entries, 1):
            try:
                changed = self._update(
                    profile,
                    section,
                    directory,
                    entry["filename"],
                    version_data=entry["version_data"],
                )
                if changed is not None:
                    updated += 1
            except (ModrinthError, ModrinthFileNotFound):
                pass
            finally:
                if progress:
                    progress(index, total)
        return updated

    def set_enabled(
        self,
        profile: str,
        section: str,
        filenames: list[str],
        enabled: bool,
    ) -> None:
        """Enable or disable several content files at once."""
        directory, extension, _ = self._section(section)
        disabled_ext = config.cfg.files.disabled_ext
        root = self._directory(profile, directory)
        for filename in filenames:
            path = root / filename
            if not path.exists():
                continue
            is_enabled = path.name.endswith(extension)
            if is_enabled == enabled:
                continue
            if enabled and path.name.endswith(disabled_ext):
                path.rename(
                    path.with_name(path.name.removesuffix(disabled_ext))
                )
            elif not enabled and is_enabled:
                path.rename(path.with_name(path.name + disabled_ext))
        self._invalidate()

    def delete_many(
        self, profile: str, section: str, filenames: list[str]
    ) -> None:
        """Delete several content files from a profile."""
        if section == config.cfg.content.sections.mods:
            for filename in filenames:
                self.delete_mod(profile, filename)
            return
        for filename in filenames:
            self.delete_resourcepack(profile, filename)

    def update_mod(
        self, profile: str, filename: str, loader: str, game_version: str
    ) -> bool:
        """Update a mod to its latest compatible Modrinth version."""
        return (
            self._update(
                profile,
                config.cfg.content.sections.mods,
                config.cfg.files.mods_dir,
                filename,
                loader,
                game_version,
            )
            is not None
        )

    def update_resourcepack(self, profile: str, filename: str) -> bool:
        """Update a resource pack to its latest Modrinth version."""
        index = self.rp_index(profile)
        old_title = index.get(filename) or index.get(
            filename.removesuffix(config.cfg.files.disabled_ext)
        )
        changed = self._update(
            profile,
            config.cfg.content.sections.resourcepacks,
            config.cfg.files.resourcepacks_dir,
            filename,
        )
        if changed is None:
            return False
        self._forget_rp_title(profile, filename)
        if old_title:
            self._set_rp_title(profile, changed, old_title)
        return True

    def _update(
        self,
        profile: str,
        section: str,
        directory: str,
        filename: str,
        loader: str | None = None,
        game_version: str | None = None,
        version_data: dict | None = None,
        progress: Callable[[int, int], None] | None = None,
    ) -> str | None:
        """Replace outdated content with its latest compatible file."""
        directory_path = self._directory(profile, directory)
        old_path = directory_path / filename
        project_id, version_id, _ = self._resolve_source(
            profile, section, old_path, filename
        )
        if not project_id or not version_id:
            return None
        if version_data is None:
            version_data = self.modrinth.latest_version(
                project_id, loader, game_version
            )
        if version_data["id"] == version_id:
            return None

        old_enabled = not old_path.name.endswith(config.cfg.files.disabled_ext)
        new_path = self.modrinth.download_version(
            version_data, directory_path, progress
        )
        if new_path != old_path and old_path.exists():
            old_path.unlink()
        if not old_enabled:
            new_path = new_path.rename(
                new_path.with_name(
                    new_path.name + config.cfg.files.disabled_ext
                )
            )
        self._forget_source(profile, section, filename)
        self._record(
            profile,
            section,
            new_path.name,
            project_id,
            version_data["id"],
            version_data.get("version_number"),
        )
        self._invalidate()
        return new_path.name

    def _index_path(self, profile: str) -> Path:
        """Return path to the content source index of a profile."""
        return self.profiles.directory(profile) / config.cfg.files.content_index

    def _index(self, profile: str) -> dict:
        """Load the Modrinth source index of a profile."""
        path = self._index_path(profile)
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                return data if isinstance(data, dict) else {}
            except (OSError, json.JSONDecodeError):
                pass
        return {}

    def _write_index(self, profile: str, index: dict) -> None:
        """Persist the content source index atomically."""
        path = self._index_path(profile)
        if any(index.values()):
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + config.cfg.files.tmp_suffix)
            tmp.write_text(json.dumps(index, indent=2), encoding="utf-8")
            tmp.replace(path)
        elif path.exists():
            path.unlink()

    def _source(self, profile: str, section: str, filename: str) -> dict:
        """Return the Modrinth source entry of a content file."""
        base = filename.removesuffix(config.cfg.files.disabled_ext)
        return self._index(profile).get(section, {}).get(base, {})

    def source(
        self, profile: str, section: str, filename: str
    ) -> tuple[str | None, str | None]:
        """Return the stored Modrinth project and version ids of a file."""
        source = self._source(profile, section, filename)
        return (
            source.get(config.cfg.content.project_key),
            source.get(config.cfg.content.version_key),
        )

    def _resolve_source(
        self,
        profile: str,
        section: str,
        path: Path,
        filename: str,
    ) -> tuple[str | None, str | None, str | None]:
        """Return indexed source or identify the file on Modrinth by hash."""
        source = self._source(profile, section, filename)
        project_id = source.get(config.cfg.content.project_key)
        version_id = source.get(config.cfg.content.version_key)
        if project_id and version_id:
            return (
                project_id,
                version_id,
                source.get(config.cfg.content.version_number_key),
            )
        if not path.exists():
            return None, None, None
        with path.open("rb") as archive:
            digest = hashlib.file_digest(
                archive, config.cfg.modrinth.file_hash_algorithm
            ).hexdigest()
        version_data = self.modrinth.version_by_hash(digest)
        if not version_data:
            raise ModrinthFileNotFound(filename)
        project_id = version_data.get("project_id")
        version_id = version_data.get("id")
        version_number = version_data.get("version_number")
        if project_id and version_id:
            self._record(
                profile,
                section,
                filename,
                project_id,
                version_id,
                version_number,
            )
        return project_id, version_id, version_number

    def _record(
        self,
        profile: str,
        section: str,
        filename: str,
        project_id: str,
        version_id: str,
        version_number: str | None = None,
    ) -> None:
        """Record the Modrinth source of an installed content file."""
        with self._index_lock:
            index = self._index(profile)
            base = filename.removesuffix(config.cfg.files.disabled_ext)
            source = {
                config.cfg.content.project_key: project_id,
                config.cfg.content.version_key: version_id,
            }
            if version_number:
                source[config.cfg.content.version_number_key] = version_number
            index.setdefault(section, {})[base] = source
            self._write_index(profile, index)

    def _forget_source(self, profile: str, section: str, filename: str) -> None:
        """Drop a content file from the Modrinth source index."""
        with self._index_lock:
            index = self._index(profile)
            entries = index.get(section)
            if not entries:
                return
            base = filename.removesuffix(config.cfg.files.disabled_ext)
            if entries.pop(base, None) is None:
                return
            if not entries:
                index.pop(section, None)
            self._write_index(profile, index)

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
        key = filename.removesuffix(config.cfg.files.disabled_ext)
        index[key] = title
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
