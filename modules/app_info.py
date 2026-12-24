"""Application version and installation source detection."""

from __future__ import annotations

import sys
import tomllib
from pathlib import Path

from modules import config, i18n


class AppInfo:
    """Version and distribution channel of the running application."""

    def __init__(self) -> None:
        self.version = self._version()
        self.source = self._source()

    def _version(self) -> str:
        """Return the packaged version, falling back to pyproject.toml."""
        if config.cfg.app.version:
            return config.cfg.app.version
        path = config.ROOT / config.cfg.files.project
        try:
            project = tomllib.loads(path.read_text(encoding="utf-8"))
            return project["project"]["version"]
        except (OSError, KeyError, ValueError):
            return ""

    def _source(self) -> str:
        """Return the key of the channel the application runs from."""
        distribution = config.cfg.distribution
        package = config.cfg.app.name.lower()
        root = config.ROOT.resolve()
        if sys.platform == "win32":
            bases = [root]
            if getattr(sys, "frozen", False):
                bases.append(Path(sys.executable).resolve().parent)
            marker = distribution.windows_marker
            if any((base / marker).exists() for base in bases):
                return "windows"
            if getattr(sys, "frozen", False):
                return "portable"
        if Path(distribution.flatpak_marker).exists():
            return "flatpak"
        deb_root = Path(distribution.deb_path.format(package=package))
        if root == deb_root or deb_root in root.parents:
            return "deb"
        if (root / distribution.source_marker).exists():
            return "source"
        return "unknown"

    def source_label(self) -> str:
        """Return the translated name of the installation channel."""
        return i18n.t(config.cfg.distribution.source_keys[self.source])
