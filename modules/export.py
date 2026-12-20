"""Export a profile as a .zip archive or a Modrinth .mrpack modpack."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING

from modules import config

if TYPE_CHECKING:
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
        self, profile: str, selection: list[str], destination: Path
    ) -> Path:
        """Write the selected profile files into a plain .zip archive."""
        with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as archive:
            for name in selection:
                self._add_path(archive, self._path(profile, name), name)
        return destination

    def export_mrpack(
        self,
        profile: str,
        selection: list[str],
        destination: Path,
        meta: dict,
    ) -> Path:
        """Write a Modrinth modpack with an index and overrides."""
        files, overrides = self._split_selection(profile, selection)
        index = {
            "formatVersion": config.cfg.export.mrpack_format_version,
            "game": config.cfg.export.mrpack_game,
            "versionId": meta.get(config.cfg.export.version_key, ""),
            "name": meta.get(config.cfg.export.name_key, profile),
            "author": meta.get(config.cfg.export.author_key, ""),
            "files": files,
            "dependencies": self._dependencies(profile),
        }
        with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(
                config.cfg.files.mrpack_index, json.dumps(index, indent=2)
            )
            for name in overrides:
                self._add_path(
                    archive,
                    self._path(profile, name),
                    f"{config.cfg.export.overrides_dir}/{name}",
                )
            self._add_icon(archive, meta.get(config.cfg.export.icon_key))
        return destination

    def _path(self, profile: str, name: str) -> Path:
        """Return the top-level path of a profile entry."""
        return self.profiles.directory(profile) / name

    def _add_path(
        self, archive: zipfile.ZipFile, path: Path, arcname: str
    ) -> None:
        """Add a file or a directory tree to the archive."""
        if path.is_dir():
            for child in sorted(path.iterdir()):
                self._add_path(archive, child, f"{arcname}/{child.name}")
        elif path.is_file():
            archive.write(path, arcname)

    def _split_selection(
        self, profile: str, selection: list[str]
    ) -> tuple[list[dict], list[str]]:
        """Split selection into downloadable mod entries and overrides."""
        mods_dir = config.cfg.files.mods_dir
        section = config.cfg.content.sections.mods
        files: list[dict] = []
        overrides: list[str] = []
        for name in selection:
            if name != mods_dir:
                overrides.append(name)
                continue
            directory = self._path(profile, name)
            for item in sorted(directory.iterdir()):
                entry = self._mod_entry(profile, section, item)
                if entry:
                    files.append(entry)
                else:
                    overrides.append(f"{mods_dir}/{item.name}")
        return files, overrides

    def _mod_entry(self, profile: str, section: str, item: Path) -> dict | None:
        """Return a downloadable mrpack file entry for a tracked Modrinth mod."""
        if not item.name.endswith(config.cfg.files.mod_ext):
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
        if not file_data or not file_data.get("downloads"):
            return None
        return {
            "path": f"{config.cfg.files.mods_dir}/{item.name}",
            "hashes": file_data.get("hashes", {}),
            "env": {"client": "required", "server": "required"},
            "downloads": file_data["downloads"],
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

    def _add_icon(
        self, archive: zipfile.ZipFile, icon: Path | str | None
    ) -> None:
        """Add the chosen icon file to the archive root."""
        if not icon:
            return
        icon_path = Path(icon)
        if icon_path.is_file():
            archive.write(icon_path, config.cfg.export.icon_file)
