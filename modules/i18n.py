"""Application locale management."""

from __future__ import annotations

import json
from pathlib import Path

import yaml
from sycm import ConfigManager

from modules import config

_manager: LocaleManager | None = None


class _Untranslated:
    """Fallback that returns attribute names as-is."""

    def __getattr__(self, name: str) -> str:
        return name


class LocaleManager:
    """Persistent application locale with translation lookup."""

    def __init__(self, locale_file: Path, locales_dir: Path):
        self.locale_file = locale_file
        self.locales_dir = locales_dir
        self.locale = config.cfg.i18n.default_locale
        self.cfg: ConfigManager | None = None
        self.load()

    def load(self) -> None:
        """Read the persisted locale and its translations."""
        if self.locale_file.exists():
            try:
                data = json.loads(self.locale_file.read_text(encoding="utf-8"))
                self.locale = data.get("locale", self.locale)
            except OSError, json.JSONDecodeError:
                pass
        self._load_translations()

    def save(self) -> None:
        """Persist the active locale."""
        try:
            self.locale_file.parent.mkdir(parents=True, exist_ok=True)
            self.locale_file.write_text(
                json.dumps({"locale": self.locale}, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass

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
            except OSError, ValueError, yaml.YAMLError:
                self.cfg = None

    def set_locale(self, code: str) -> None:
        """Switch locale, persist and reload its translations."""
        if code != self.locale:
            self.locale = code
            self.save()
            self._load_translations()

    def t(self, key: str, **kwargs: object) -> str:
        """Format a translated string with placeholders."""
        if self.cfg is None:
            return key
        return self.cfg.get(key, key).format(**kwargs)


def init(root: Path) -> None:
    """Create the shared locale manager for the given data root."""
    global _manager
    _manager = LocaleManager(
        root / config.cfg.files.i18n_file,
        Path(config.cfg.i18n.locales_dir),
    )


def get() -> LocaleManager | None:
    """Return the shared locale manager, if initialized."""
    return _manager


def t(key: str, **kwargs: object) -> str:
    """Format a translated string with placeholders for the active locale."""
    return _manager.t(key, **kwargs) if _manager else key


def __getattr__(name: str) -> object:
    """Expose the active locale's strings as the module attribute cfg."""
    if name != "cfg":
        raise AttributeError(name)
    manager = _manager
    if manager is None or manager.cfg is None:
        return _Untranslated()
    return manager.cfg
