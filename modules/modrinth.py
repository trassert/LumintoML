"""Modrinth API client for searching and downloading projects."""

from __future__ import annotations

import json
import re
import threading
import zipfile
from typing import TYPE_CHECKING

import requests

from . import config, i18n

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


class ModrinthError(Exception):
    """Base exception for Modrinth service errors."""

    def __init__(self, project_id: str) -> None:
        super().__init__(i18n.t("no_compatible_version", project_id=project_id))


class ModrinthFileNotFound(Exception):
    """Raised when a local file cannot be identified on Modrinth."""

    def __init__(self, filename: str) -> None:
        super().__init__(i18n.t("not_on_modrinth", filename=filename))


class ModrinthService:
    """Search and download projects from Modrinth."""

    def __init__(self) -> None:
        self.base = config.cfg.modrinth.api_url
        self._local = threading.local()

    def _session(self) -> requests.Session:
        """Return the keep-alive session of the current thread."""
        session = getattr(self._local, "session", None)
        if session is None:
            session = requests.Session()
            session.headers["User-Agent"] = config.cfg.modrinth.user_agent
            self._local.session = session
        return session

    def _request(
        self, url: str, params: dict | None = None
    ) -> requests.Response:
        """Perform a GET request and raise on HTTP errors."""
        response = self._session().get(
            url, params=params, timeout=config.cfg.modrinth.timeout
        )
        response.raise_for_status()
        return response

    def fetch(self, url: str) -> bytes:
        """Download raw bytes over the shared keep-alive session."""
        return self._request(url).content

    def icon_url(self, url: str) -> str:
        """Return a PNG variant of a Modrinth WebP icon URL."""
        settings = config.cfg.modrinth
        suffix = settings.icon_webp_suffix
        if not url.lower().endswith(suffix):
            return url
        stem = url[: -len(suffix)]
        stem = re.sub(settings.icon_size_pattern, "", stem)
        return f"{stem}{settings.icon_png_suffix}"

    def fetch_icon(self, url: str) -> bytes:
        """Download an icon, preferring PNG over the WebP thumbnail."""
        png = self.icon_url(url)
        if png == url:
            return self.fetch(url)
        try:
            return self.fetch(png)
        except requests.RequestException:
            return self.fetch(url)

    def _get(self, path: str, params: dict | None = None) -> dict:
        """Fetch and decode a JSON API response."""
        return self._request(f"{self.base}/{path}", params).json()

    def search(
        self,
        project_type: str,
        query: str,
        offset: int = 0,
        loader: str | None = None,
        version: str | None = None,
    ) -> dict:
        """Search projects of a type with optional loader and version filters."""
        facets = [
            [config.cfg.modrinth.facets.project_type.format(value=project_type)]
        ]
        if loader:
            facets.append(
                [config.cfg.modrinth.facets.loader.format(value=loader)]
            )
        if version:
            facets.append(
                [config.cfg.modrinth.facets.version.format(value=version)]
            )
        return self._get(
            config.cfg.modrinth.paths.search,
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
        """Get versions of a project, optionally filtered by loader and version."""
        params = {}
        if loader:
            params["loaders"] = json.dumps([loader])
        if version:
            params["game_versions"] = json.dumps([version])
        path = config.cfg.modrinth.paths.versions.format(project=project_id)
        return self._get(path, params)

    def _primary_file(self, version_data: dict) -> dict:
        """Return the primary file of a version."""
        return next(
            (file for file in version_data["files"] if file["primary"]),
            version_data["files"][0],
        )

    def _download_file(
        self,
        file: dict,
        directory: Path,
        progress: Callable[[int, int], None] | None = None,
    ) -> Path:
        """Download an API file entry into a directory with optional progress."""
        target = directory / file["filename"]
        directory.mkdir(parents=True, exist_ok=True)
        response = self._session().get(
            file["url"], stream=True, timeout=config.cfg.modrinth.timeout
        )
        response.raise_for_status()
        total = int(response.headers.get("Content-Length", 0))
        done = 0
        if progress:
            progress(0, total)
        with target.open("wb") as handle:
            for chunk in response.iter_content(
                chunk_size=config.cfg.modrinth.chunk_size
            ):
                if not chunk:
                    continue
                handle.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
        return target

    def version_by_hash(self, digest: str) -> dict | None:
        """Identify a version on Modrinth by its file hash."""
        path = config.cfg.modrinth.paths.version_file.format(hash=digest)
        params = {
            config.cfg.modrinth.hash_param: config.cfg.modrinth.file_hash_algorithm
        }
        try:
            return self._get(path, params)
        except requests.HTTPError as error:
            if error.response is not None and error.response.status_code == 404:
                return None
            raise

    def version(self, version_id: str) -> dict:
        """Fetch a specific version by ID."""
        return self._get(
            config.cfg.modrinth.paths.version.format(version=version_id)
        )

    def project(self, project_id: str) -> dict:
        """Fetch a project by ID."""
        return self._get(
            config.cfg.modrinth.paths.project.format(project=project_id)
        )

    def latest_version(
        self,
        project_id: str,
        loader: str | None = None,
        game_version: str | None = None,
    ) -> dict:
        """Return the latest compatible version of a project."""
        versions = self.versions(project_id, loader, game_version)
        if not versions:
            raise ModrinthError(project_id)
        return versions[0]

    def download_version(
        self,
        version_data: dict,
        directory: Path,
        progress: Callable[[int, int], None] | None = None,
    ) -> Path:
        """Download the primary file of a specific version."""
        return self._download_file(
            self._primary_file(version_data), directory, progress
        )

    def download(
        self,
        project_id: str,
        loader: str | None,
        game_version: str | None,
        directory: Path,
        progress: Callable[[int, int], None] | None = None,
    ) -> tuple[Path, dict]:
        """Download the latest compatible version and return path and data."""
        version_data = self.latest_version(project_id, loader, game_version)
        path = self.download_version(version_data, directory, progress)
        return path, version_data

    def download_modpack_version(
        self, version_id: str, directory: Path
    ) -> Path:
        """Download a specific modpack version file."""
        version_data = self.version(version_id)
        return self._download_file(self._primary_file(version_data), directory)

    def read_modpack_index(self, mrpack: Path) -> dict:
        """Parse the modpack index embedded in a downloaded mrpack file."""
        index_name = config.cfg.files.mrpack_index
        with zipfile.ZipFile(mrpack) as archive:
            return json.loads(archive.read(index_name))
