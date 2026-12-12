"""Modrinth API client for searching and downloading mods and modpacks."""

from __future__ import annotations

import json
import zipfile
from typing import TYPE_CHECKING

import requests

from . import config, i18n

if TYPE_CHECKING:
    from pathlib import Path


class ModrinthError(Exception):
    """Base exception for Modrinth service errors."""

    def __init__(self, project_id: str) -> None:
        super().__init__(i18n.t("no_compatible_version", project_id=project_id))


class ModrinthService:
    """Search and download mods and modpacks from Modrinth."""

    def __init__(self) -> None:
        self.base = config.cfg.modrinth.api_url
        self.session = requests.Session()
        self.session.headers["User-Agent"] = config.cfg.modrinth.user_agent

    def _request(
        self, url: str, params: dict | None = None
    ) -> requests.Response:
        response = self.session.get(
            url, params=params, timeout=config.cfg.modrinth.timeout
        )
        response.raise_for_status()
        return response

    def fetch(self, url: str) -> bytes:
        """Download raw bytes over the shared keep-alive session."""
        return self._request(url).content

    def _get(self, path: str, params: dict | None = None) -> dict:
        return self._request(f"{self.base}/{path}", params).json()

    def search_mods(
        self, query: str, loader: str, version: str, offset: int = 0
    ) -> dict:
        """Search mods for a specific loader and Minecraft version with pagination."""
        facets = [
            ["project_type:mod"],
            [f"categories:{loader}"],
            [f"versions:{version}"],
        ]
        return self._get(
            "search",
            {
                "query": query,
                "facets": json.dumps(facets),
                "limit": config.cfg.modrinth.search_limit,
                "offset": offset,
            },
        )

    def search_modpacks(
        self, query: str, loader: str, version: str, offset: int = 0
    ) -> dict:
        """Search modpacks for a specific loader and Minecraft version with pagination."""
        facets = [
            ["project_type:modpack"],
            [f"categories:{loader}"],
            [f"versions:{version}"],
        ]
        return self._get(
            "search",
            {
                "query": query,
                "facets": json.dumps(facets),
                "limit": config.cfg.modrinth.search_limit,
                "offset": offset,
            },
        )

    def search_resourcepacks(self, query: str, offset: int = 0) -> dict:
        """Search resource packs with pagination."""
        facets = [["project_type:resourcepack"]]
        return self._get(
            "search",
            {
                "query": query,
                "facets": json.dumps(facets),
                "limit": config.cfg.modrinth.search_limit,
                "offset": offset,
            },
        )

    def versions(
        self,
        project_id: str,
        loader: str | None = None,
        version: str | None = None,
    ) -> list[dict]:
        """Get versions of a project, optionally filtered by loader and game version."""
        params = {}
        if loader:
            params["loaders"] = json.dumps([loader])
        if version:
            params["game_versions"] = json.dumps([version])
        return self._get(f"project/{project_id}/version", params)

    def download(
        self, project_id: str, loader: str, game_version: str, directory: Path
    ) -> Path:
        """Download the latest compatible version's primary file."""
        versions = self.versions(project_id, loader, game_version)
        if not versions:
            raise ModrinthError(project_id)
        latest = versions[0]
        file = next(
            (f for f in latest["files"] if f["primary"]), latest["files"][0]
        )
        target = directory / file["filename"]
        directory.mkdir(parents=True, exist_ok=True)
        target.write_bytes(self.fetch(file["url"]))
        return target

    def download_modpack_version(
        self, project_id: str, version_id: str, directory: Path
    ) -> Path:
        """Download a specific modpack version file."""
        version_data = self._get(f"version/{version_id}")
        file = next(
            (f for f in version_data["files"] if f["primary"]),
            version_data["files"][0],
        )
        target = directory / file["filename"]
        directory.mkdir(parents=True, exist_ok=True)
        target.write_bytes(self.fetch(file["url"]))
        return target

    def get_version_data(self, version_id: str) -> dict:
        """Get full version data including files."""
        return self._get(f"version/{version_id}")

    def read_modpack_index(self, mrpack: Path) -> dict:
        """Parse the modpack index embedded in a downloaded mrpack file."""
        index_name = config.cfg.files.mrpack_index
        with zipfile.ZipFile(mrpack) as archive:
            return json.loads(archive.read(index_name))

    def extract_overrides(self, mrpack: Path, directory: Path) -> None:
        """Write embedded override files from a modpack into the profile."""
        prefix = config.cfg.files.mrpack_overrides_prefix
        with zipfile.ZipFile(mrpack) as archive:
            for name in archive.namelist():
                if not name.startswith(prefix + "/"):
                    continue
                target = directory / name.removeprefix(prefix + "/")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.read(name))
