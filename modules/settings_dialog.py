"""Application settings window."""

from __future__ import annotations

from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gtk  # noqa: E402

from modules import config, i18n  # noqa: E402
from modules.app_info import AppInfo  # noqa: E402

if TYPE_CHECKING:
    from collections.abc import Callable


class SettingsDialog(Adw.PreferencesWindow):
    """Language preferences window."""

    def __init__(self, parent: Gtk.Window, on_changed: Callable[[], None]):
        super().__init__(
            title=i18n.cfg.settings,
            transient_for=parent,
            modal=True,
            default_width=config.cfg.layout.settings_width,
            default_height=config.cfg.layout.settings_height,
        )
        self.on_changed = on_changed
        self.group = Adw.PreferencesGroup(title=i18n.cfg.general)
        self.row = Adw.ActionRow(title=i18n.cfg.language)
        self.row.set_subtitle(i18n.cfg.select_language)

        labels = [
            f"{locale[2]} {locale[1]}" if len(locale) > 2 else locale[1]
            for locale in config.cfg.i18n.locales
        ]
        self.selector = Gtk.DropDown.new_from_strings(labels)
        self.selector.set_valign(Gtk.Align.CENTER)
        self.selector.set_selected(self._current_index())
        self.selector.connect("notify::selected", self._on_selected)

        self.row.add_suffix(self.selector)
        self.group.add(self.row)

        self.info = AppInfo()
        self.about = Adw.PreferencesGroup(title=i18n.cfg.about)
        self.version_row = Adw.ActionRow(
            title=i18n.cfg.version,
            subtitle=self.info.version or i18n.cfg.unknown,
        )
        self.source_row = Adw.ActionRow(
            title=i18n.cfg.installation_source,
            subtitle=self.info.source_label(),
        )
        self.about.add(self.version_row)
        self.about.add(self.source_row)

        page = Adw.PreferencesPage()
        page.add(self.group)
        page.add(self.about)
        self.add(page)

    def _current_index(self) -> int:
        """Return the index of the active locale."""
        manager = i18n.get()
        current = manager.locale if manager else config.cfg.i18n.default_locale
        for index, (code, *_) in enumerate(config.cfg.i18n.locales):
            if code == current:
                return index
        return 0

    def _on_selected(self, selector: Gtk.DropDown, _param) -> None:
        """Persist the selected locale and refresh the interface."""
        code = config.cfg.i18n.locales[selector.get_selected()][0]
        manager = i18n.get()
        if manager:
            manager.set_locale(code)
        self.on_changed()

    def apply_labels(self) -> None:
        """Re-apply translated labels after a locale change."""
        self.set_title(i18n.cfg.settings)
        self.group.set_title(i18n.cfg.general)
        self.row.set_title(i18n.cfg.language)
        self.row.set_subtitle(i18n.cfg.select_language)
        self.about.set_title(i18n.cfg.about)
        self.version_row.set_title(i18n.cfg.version)
        self.version_row.set_subtitle(self.info.version or i18n.cfg.unknown)
        self.source_row.set_title(i18n.cfg.installation_source)
        self.source_row.set_subtitle(self.info.source_label())
