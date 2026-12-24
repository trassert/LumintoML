"""Configuration access rooted at the project directory."""

from __future__ import annotations

from pathlib import Path

import yaml
from sycm import ConfigSection

ROOT = Path(__file__).resolve().parent.parent


class ConfigFile:
    """YAML configuration loaded as UTF-8 with optional defaults."""

    def __init__(self, path: Path, defaults: Path | None = None):
        self.path = path
        self.defaults = defaults
        self._data = self._load()

    @staticmethod
    def _read(path: Path) -> object:
        """Read and parse a YAML file as UTF-8."""
        return yaml.safe_load(path.read_text(encoding="utf-8"))

    def _load(self) -> ConfigSection:
        """Load the configuration, creating it from defaults if missing."""
        default_data = (
            self._read(self.defaults) if self.defaults is not None else None
        )
        if not self.path.exists() and self.defaults is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                self.defaults.read_text(encoding="utf-8"), encoding="utf-8"
            )
        return ConfigSection(self._read(self.path) or {}, default_data)

    def __getattr__(self, name: str) -> object:
        """Delegate attribute access to the loaded configuration."""
        return getattr(self._data, name)


cfg = ConfigFile(ROOT / "config.yml", ROOT / "defaults" / "config.yml")
