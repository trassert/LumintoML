"""Account button widget for header bar."""

from __future__ import annotations

from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Pango", "1.0")

from gi.repository import Adw, Gtk, Pango  # noqa: E402

from modules import config, i18n  # noqa: E402
from modules.responsive import responsive  # noqa: E402
from modules.utils import ask_name  # noqa: E402

if TYPE_CHECKING:
    from modules.users import UserManager


class AccountButton(Gtk.MenuButton):
    """Header button with the account list."""

    def __init__(self, users: UserManager):
        super().__init__(tooltip_text=i18n.cfg.account)
        self.users = users
        self.add_css_class("flat")

        self.avatar = Adw.Avatar(
            size=config.cfg.layout.avatar_header, show_initials=True
        )
        responsive.bind(self.avatar, size=config.cfg.layout.avatar_header)
        self.nick = Gtk.Label(
            max_width_chars=config.cfg.layout.nick_max_width,
            ellipsize=Pango.EllipsizeMode.END,
        )

        child = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL,
            spacing=config.cfg.layout.row_spacing,
        )
        responsive.bind(child, spacing=config.cfg.layout.row_spacing)
        child.append(self.avatar)
        child.append(self.nick)
        self.set_child(child)

        self.popover = Gtk.Popover()
        self.set_popover(self.popover)
        self.connect("notify::active", self._on_toggled)
        self.refresh()

    def refresh(self) -> None:
        name = self.users.current()["name"]
        self.avatar.set_text(name)
        self.nick.set_text(name)

    def _on_toggled(self, *_args) -> None:
        if self.get_active():
            self.popover.set_child(self._build_list())

    def _build_list(self) -> Gtk.Widget:
        box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=responsive.scaled(config.cfg.layout.popover_spacing),
            margin_top=responsive.scaled(config.cfg.layout.popover_margin),
            margin_start=responsive.scaled(config.cfg.layout.popover_margin),
            margin_end=responsive.scaled(config.cfg.layout.popover_margin),
        )
        box.set_size_request(
            responsive.scaled(config.cfg.layout.popover_width), -1
        )

        listing = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        listing.add_css_class("boxed-list")
        for name in self.users.names():
            listing.append(self._build_row(name))

        add_btn = Gtk.Button(
            label=i18n.cfg.add_account, icon_name=config.cfg.icons.add
        )
        add_btn.add_css_class("flat")
        add_btn.connect("clicked", self._on_add)

        box.append(listing)
        box.append(add_btn)
        return box

    def _build_row(self, name: str) -> Adw.ActionRow:
        active = name == self.users.active
        row = Adw.ActionRow(title=name)
        row.add_prefix(
            Adw.Avatar(
                size=responsive.scaled(config.cfg.layout.avatar_row),
                show_initials=True,
                text=name,
            )
        )

        if active:
            mark = Gtk.Image.new_from_icon_name(config.cfg.icons.check)
            mark.add_css_class("accent")
            row.add_suffix(mark)
        else:
            row.set_activatable(True)
            row.connect("activated", self._on_select, name)

        if len(self.users.users) > 1:
            rm_btn = Gtk.Button(
                icon_name=config.cfg.icons.remove,
                tooltip_text=i18n.cfg.remove_account,
                valign=Gtk.Align.CENTER,
            )
            rm_btn.add_css_class("flat")
            rm_btn.connect("clicked", self._on_remove, name)
            row.add_suffix(rm_btn)
        return row

    def _on_select(self, _row, name: str) -> None:
        self.users.select(name)
        self.refresh()
        self.popdown()

    def _on_remove(self, _btn, name: str) -> None:
        self.users.remove(name)
        self.refresh()
        self.popover.set_child(self._build_list())

    def _on_add(self, _btn) -> None:
        self.popdown()
        ask_name(
            self,
            i18n.cfg.add_account,
            i18n.cfg.add_account_desc,
            i18n.cfg.add,
            lambda n: bool(n) and n not in self.users.names(),
            self._accept_new,
        )

    def _accept_new(self, name: str) -> None:
        self.users.add(name)
        self.refresh()

    def apply_labels(self) -> None:
        self.set_tooltip_text(i18n.cfg.account)
