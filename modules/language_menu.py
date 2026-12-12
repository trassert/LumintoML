"""Language selector widget for the header bar."""

from __future__ import annotations

from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gtk, Pango  # noqa: E402

from modules import config, i18n  # noqa: E402

if TYPE_CHECKING:
    from collections.abc import Callable


class LanguageMenu(Gtk.MenuButton):
    """Header button with the language list."""

    def __init__(self, on_change: Callable[[], None] | None = None):
        super().__init__(tooltip_text=i18n.t("language"))
        self.on_change = on_change
        self.add_css_class("flat")

        self.nick = Gtk.Label(
            max_width_chars=config.cfg.layout.nick_max_width,
            ellipsize=Pango.EllipsizeMode.END,
        )
        child = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        child.append(self.nick)
        self.set_child(child)

        self.popover = Gtk.Popover()
        self.set_popover(self.popover)
        self.connect("notify::active", self._on_toggled)
        self.refresh()

    def refresh(self) -> None:
        manager = i18n.get()
        self.nick.set_text(self._title_for(manager.locale if manager else ""))

    def _title_for(self, code: str) -> str:
        return dict(config.cfg.i18n.locales).get(code, code)

    def _on_toggled(self, *_args) -> None:
        if self.get_active():
            self.popover.set_child(self._build_list())

    def _build_list(self) -> Gtk.Widget:
        manager = i18n.get()
        box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=6,
            margin_top=6,
            margin_start=6,
            margin_end=6,
        )
        box.set_size_request(config.cfg.layout.popover_width, -1)

        listing = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        listing.add_css_class("boxed-list")
        for code, title in config.cfg.i18n.locales:
            listing.append(self._build_row(code, title, manager))

        box.append(listing)
        return box

    def _build_row(
        self, code: str, title: str, manager: i18n.LocaleManager | None
    ) -> Adw.ActionRow:
        row = Adw.ActionRow(title=title)
        row.add_prefix(
            Adw.Avatar(
                size=config.cfg.layout.avatar_row,
                show_initials=True,
                text=code,
            )
        )
        if manager and code == manager.locale:
            mark = Gtk.Image.new_from_icon_name(config.cfg.icons.check)
            mark.add_css_class("accent")
            row.add_suffix(mark)
        else:
            row.set_activatable(True)
            row.connect("activated", self._on_select, code)
        return row

    def _on_select(self, _row: Gtk.Widget, code: str) -> None:
        manager = i18n.get()
        if manager:
            manager.set_locale(code)
        self.refresh()
        self.popdown()
        if self.on_change:
            self.on_change()
