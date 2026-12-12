"""Single-file launcher settings storage."""

from __future__ import annotations

from typing import TYPE_CHECKING

import yaml

from modules import config

if TYPE_CHECKING:
    from pathlib import Path


class Settings:
    """Every launcher setting in one YAML file."""

    def __init__(self, path: Path):
        self.path = path
        self.data: dict = self._load()

    def _load(self) -> dict:
        if not self.path.exists():
            return {}
        try:
            return yaml.safe_load(self.path.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError):
            return {}

    def _save(self) -> None:
        """Persist the store atomically; ignore a read-only filesystem."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(
                self.path.name + config.cfg.files.tmp_suffix
            )
            tmp.write_text(
                yaml.safe_dump(self.data, allow_unicode=True, sort_keys=False),
                encoding="utf-8",
            )
            tmp.replace(self.path)
        except OSError:
            pass

    def get(self, key: str, default: object = None) -> object:
        """Return a stored setting or the default value."""
        return self.data.get(key, default)

    def set(self, key: str, value: object) -> None:
        """Store a setting section and persist it atomically."""
        self.data[key] = value
        self._save()
