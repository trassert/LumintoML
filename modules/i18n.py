"""Application locale management."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import yaml
from sycm import ConfigManager

from modules import config

if TYPE_CHECKING:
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
        self.locale = settings.get("locale") or config.cfg.i18n.default_locale
        self.cfg: ConfigManager | None = None
        self._load_translations()

    def _load_translations(self) -> None:
        """Load the active locale file through sycm."""
        code = self.locale
        path = self.locales_dir / f"{code}.yml"
        if not path.exists():
            code = config.cfg.i18n.default_locale
            path = self.locales_dir / f"{code}.yml"
        self.locale = code
        if path.exists():
            try:
                self.cfg = ConfigManager(str(path))
            except (OSError, ValueError, yaml.YAMLError):
                self.cfg = None

    def set_locale(self, code: str) -> None:
        """Switch locale, persist and reload its translations."""
        if code != self.locale:
            self.locale = code
            self.settings.set("locale", code)
            self._load_translations()


def init(settings: Settings) -> None:
    """Create the shared locale manager."""
    global _manager
    _manager = LocaleManager(settings, Path(config.cfg.i18n.locales_dir))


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
