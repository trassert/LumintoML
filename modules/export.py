"""Export a profile as a .zip archive or a Modrinth .mrpack modpack."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING

from modules import config

if TYPE_CHECKING:
    from collections.abc import Callable

    from modules.minecraft_service import MinecraftService


class ExportService:
    """Package profile files and remember per-profile export metadata."""

    def __init__(self, service: MinecraftService):
        self.service = service
        self.profiles = service.profiles
        self.content = service.content
        self.modrinth = service.modrinth

    def _excluded_names(self) -> set[str]:
        """Return launcher-internal top-level names never offered for export."""
        files = config.cfg.files
        return {
            files.profile_marker,
            files.loader_meta,
            files.content_index,
            files.rp_index,
            files.versions_dir,
            files.profile_icon,
            files.mrpack_index,
            *config.cfg.export.excluded,
        }

    def entries(self, profile: str) -> list[str]:
        """Return selectable top-level files and folders of a profile."""
        directory = self.profiles.directory(profile)
        if not directory.is_dir():
            return []
        excluded = self._excluded_names()
        return sorted(
            child.name
            for child in directory.iterdir()
            if child.name not in excluded
        )

    def default_selection(self) -> list[str]:
        """Return the folders selected by default for export."""
        return [config.cfg.files.mods_dir]

    def saved(self, profile: str) -> dict:
        """Return remembered export metadata for a profile."""
        exports = self._exports()
        data = exports.get(profile)
        if not isinstance(data, dict):
            data = {}
        return {
            config.cfg.export.name_key: data.get(
                config.cfg.export.name_key, profile
            ),
            config.cfg.export.version_key: data.get(
                config.cfg.export.version_key,
                config.cfg.export.default_version,
            ),
            config.cfg.export.author_key: data.get(
                config.cfg.export.author_key, ""
            ),
            config.cfg.export.icon_key: data.get(config.cfg.export.icon_key),
            config.cfg.export.selection_key: data.get(
                config.cfg.export.selection_key, self.default_selection()
            ),
        }

    def remember(self, profile: str, meta: dict) -> None:
        """Persist export metadata for a profile in the shared settings."""
        if not self.service.settings:
            return
        exports = self._exports()
        exports[profile] = meta
        self.service.settings.set(config.cfg.settings.exports_key, exports)

    def _exports(self) -> dict:
        """Return the stored export metadata mapping."""
        if not self.service.settings:
            return {}
        exports = self.service.settings.get(config.cfg.settings.exports_key)
        return exports if isinstance(exports, dict) else {}

    def export_zip(
        self,
        profile: str,
        selection: list[str],
        destination: Path,
        progress: Callable[[int, int], None] | None = None,
    ) -> Path:
        """Write the selected profile files into a plain .zip archive."""
        entries: list[tuple[Path, str]] = []
        for name in selection:
            entries.extend(self._collect(self._path(profile, name), name))
        self._write_entries(entries, destination, progress)
        return destination

    def export_mrpack(
        self,
        profile: str,
        selection: list[str],
        destination: Path,
        meta: dict,
        progress: Callable[[int, int], None] | None = None,
    ) -> Path:
        """Write a Modrinth modpack with an index and overrides."""
        files, overrides = self._split_selection(profile, selection, progress)
        index = {
            "formatVersion": config.cfg.export.mrpack_format_version,
            "game": config.cfg.export.mrpack_game,
            "versionId": meta.get(config.cfg.export.version_key, ""),
            "name": meta.get(config.cfg.export.name_key, profile),
            "author": meta.get(config.cfg.export.author_key, ""),
            "files": files,
            "dependencies": self._dependencies(profile),
        }
        entries: list[tuple[Path, str]] = []
        for name in overrides:
            entries.extend(
                self._collect(
                    self._path(profile, name),
                    f"{config.cfg.export.overrides_dir}/{name}",
                )
            )
        icon = self._icon_path(meta.get(config.cfg.export.icon_key))
        total = len(entries) + 1 + (1 if icon else 0)
        if progress:
            progress(0, total)
        written = 0
        with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(
                config.cfg.files.mrpack_index, json.dumps(index, indent=2)
            )
            written += 1
            if progress:
                progress(written, total)
            for path, arcname in entries:
                archive.write(path, arcname)
                written += 1
                if progress:
                    progress(written, total)
            if icon:
                archive.write(icon, config.cfg.export.icon_file)
                written += 1
                if progress:
                    progress(written, total)
        return destination

    def _path(self, profile: str, name: str) -> Path:
        """Return the top-level path of a profile entry."""
        return self.profiles.directory(profile) / name

    def _collect(self, path: Path, arcname: str) -> list[tuple[Path, str]]:
        """Return archive entries for a file or a directory tree."""
        if path.is_dir():
            entries: list[tuple[Path, str]] = []
            for child in sorted(path.iterdir()):
                entries.extend(self._collect(child, f"{arcname}/{child.name}"))
            return entries
        if path.is_file():
            return [(path, arcname)]
        return []

    def _write_entries(
        self,
        entries: list[tuple[Path, str]],
        destination: Path,
        progress: Callable[[int, int], None] | None,
    ) -> None:
        """Write collected files into a zip archive with progress."""
        total = len(entries)
        if progress:
            progress(0, total)
        with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as archive:
            for index, (path, arcname) in enumerate(entries, 1):
                archive.write(path, arcname)
                if progress:
                    progress(index, total)

    def _sections(self) -> dict[str, tuple[str, str]]:
        """Map downloadable profile folders to content sections and extensions."""
        files = config.cfg.files
        return {
            files.mods_dir: (
                config.cfg.content.sections.mods,
                files.mod_ext,
            ),
            files.resourcepacks_dir: (
                config.cfg.content.sections.resourcepacks,
                files.resourcepack_ext,
            ),
        }

    def _split_selection(
        self,
        profile: str,
        selection: list[str],
        progress: Callable[[int, int], None] | None = None,
    ) -> tuple[list[dict], list[str]]:
        """Split selection into downloadable entries and overrides."""
        sections = self._sections()
        candidates = [
            (name, item)
            for name in selection
            if name in sections
            for item in sorted(self._path(profile, name).iterdir())
            if item.name != config.cfg.files.rp_index
        ]
        total = len(candidates)
        if progress:
            progress(0, total)
        entries: list[dict] = []
        overrides: list[str] = []
        processed = 0
        for name in selection:
            config_entry = sections.get(name)
            if not config_entry:
                overrides.append(name)
                continue
            section, extension = config_entry
            for candidate_name, item in candidates:
                if candidate_name != name:
                    continue
                entry = self._content_entry(
                    profile, section, name, extension, item
                )
                processed += 1
                if progress:
                    progress(processed, total)
                if entry:
                    entries.append(entry)
                else:
                    overrides.append(f"{name}/{item.name}")
        return entries, overrides

    def _content_entry(
        self,
        profile: str,
        section: str,
        directory: str,
        extension: str,
        item: Path,
    ) -> dict | None:
        """Return a downloadable mrpack file entry for tracked content."""
        if not item.name.endswith(extension):
            return None
        project_id, version_id = self.content.source(
            profile, section, item.name
        )
        if not project_id or not version_id:
            return None
        version_data = self.modrinth.version(version_id)
        file_data = next(
            (
                candidate
                for candidate in version_data.get("files", [])
                if candidate.get("filename") == item.name
            ),
            None,
        )
        if not file_data or not file_data.get("url"):
            return None
        export = config.cfg.export
        server = (
            export.mrpack_required
            if section == config.cfg.content.sections.mods
            else export.mrpack_unsupported
        )
        return {
            "path": f"{directory}/{item.name}",
            "hashes": file_data.get("hashes", {}),
            "env": {
                export.mrpack_client_key: export.mrpack_required,
                export.mrpack_server_key: server,
            },
            "downloads": [file_data["url"]],
            "fileSize": file_data.get("size", item.stat().st_size),
        }

    def _dependencies(self, profile: str) -> dict[str, str]:
        """Build the Minecraft and loader dependencies of a modpack."""
        dependencies: dict[str, str] = {}
        version = self.profiles.version(profile)
        if version:
            dependencies[config.cfg.export.minecraft_dependency] = version
        loader = self.profiles.loader(profile)
        dependency_id = next(
            (
                key
                for key, value in config.cfg.mrpack.loaders.items()
                if value == loader
            ),
            None,
        )
        if not dependency_id or not version:
            return dependencies
        try:
            _, loader_version = self.service.resolve(profile, loader, version)
        except Exception:
            return dependencies
        dependencies[dependency_id] = loader_version
        return dependencies

    def _icon_path(self, icon: Path | str | None) -> Path | None:
        """Return the chosen icon path when the file exists."""
        if not icon:
            return None
        icon_path = Path(icon)
        return icon_path if icon_path.is_file() else None
