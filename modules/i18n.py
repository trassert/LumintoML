"""Application locale management."""

from __future__ import annotations

from typing import TYPE_CHECKING

import yaml
from sycm import ConfigManager

from modules import config

if TYPE_CHECKING:
    from pathlib import Path

    from modules.settings import Settings

_manager: LocaleManager | None = None


class _Untranslated:
    """Fallback that returns attribute names as-is."""

    def __getattr__(self, name: str) -> str:
        return name


class LocaleManager:
    """Persistent application locale with translation lookup."""

    def __init__(self, settings: Settings, locales_dir: Path):
        self.settings = settings
        self.locales_dir = locales_dir
        self.locale = (
            settings.get(config.cfg.settings.locale_key)
            or config.cfg.i18n.default_locale
        )
        self.cfg: ConfigManager | None = None
        self._load_translations()

    def _path_for(self, code: str) -> Path:
        """Return the translation file path for a locale code."""
        return self.locales_dir / config.cfg.i18n.locale_file.format(code=code)

    def _load_translations(self) -> None:
        """Load the active locale file as UTF-8."""
        code = self.locale
        path = self._path_for(code)
        if not path.exists():
            code = config.cfg.i18n.default_locale
            path = self._path_for(code)
        self.locale = code
        if path.exists():
            try:
                self.cfg = ConfigManager(path, encoding="utf-8")
            except (OSError, ValueError, yaml.YAMLError):
                self.cfg = None

    def set_locale(self, code: str) -> None:
        """Switch locale, persist and reload its translations."""
        if code != self.locale:
            self.locale = code
            self.settings.set(config.cfg.settings.locale_key, code)
            self._load_translations()


def init(settings: Settings) -> None:
    """Create the shared locale manager."""
    global _manager
    _manager = LocaleManager(
        settings, config.ROOT / config.cfg.i18n.locales_dir
    )


def get() -> LocaleManager | None:
    """Return the shared locale manager, if initialized."""
    return _manager


def t(key: str, **kwargs: object) -> str:
    """Format a translated string with placeholders for the active locale."""
    manager = _manager
    if manager is None or manager.cfg is None:
        return key
    return manager.cfg.get(key, key).format(**kwargs)


def __getattr__(name: str) -> object:
    """Expose the active locale's strings as the module attribute cfg."""
    if name != "cfg":
        raise AttributeError(name)
    manager = _manager
    if manager is None or manager.cfg is None:
        return _Untranslated()
    return manager.cfg
