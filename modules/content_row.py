"""Row widget for a mod or resource pack with its actions."""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, GLib, Gtk  # noqa: E402

from modules import config, i18n  # noqa: E402
from modules.menu import Menu  # noqa: E402
from modules.responsive import responsive  # noqa: E402
from modules.utils import (  # noqa: E402
    pixbuf_from_bytes,
    set_accessible_label,
)

if TYPE_CHECKING:
    from collections.abc import Callable


class ContentRow:
    """Action row with update, switch, selection and overflow menu controls."""

    def __init__(
        self,
        item: dict,
        icon_name: str,
        update_tooltip: str,
        delete_tooltip: str,
        on_toggle: Callable[[str], None],
        on_update: Callable[[str], None],
        on_delete: Callable[[str], None],
        on_select: Callable[[str, bool], None],
        on_change_version: Callable[[str], None] | None = None,
        change_version_tooltip: str | None = None,
    ):
        self.filename = item["filename"]
        self.title = item["title"]
        self._select_mode = False
        self._update_available = False
        self.row = Adw.ActionRow(title=GLib.markup_escape_text(item["title"]))
        self.check = Gtk.CheckButton(valign=Gtk.Align.CENTER, visible=False)
        self._check_handler = self.check.connect(
            "toggled",
            lambda button: on_select(self.filename, button.get_active()),
        )
        set_accessible_label(self.check, self.title)
        image = Gtk.Image.new_from_icon_name(icon_name)
        responsive.bind(image, pixel_size=config.cfg.layout.icon_size)
        if item["icon_bytes"]:
            with contextlib.suppress(GLib.Error):
                image.set_from_pixbuf(pixbuf_from_bytes(item["icon_bytes"]))
        prefix = Gtk.Box(
            spacing=config.cfg.layout.row_spacing,
            valign=Gtk.Align.CENTER,
        )
        responsive.bind(prefix, spacing=config.cfg.layout.row_spacing)
        prefix.append(self.check)
        prefix.append(image)
        self.row.add_prefix(prefix)

        self.switch = Gtk.Switch(
            active=item["enabled"], valign=Gtk.Align.CENTER
        )
        self.switch.connect(
            "state-set",
            lambda _switch, _state: (on_toggle(self.filename), False)[1],
        )
        set_accessible_label(self.switch, self.title)
        self.warning = Gtk.Image.new_from_icon_name(config.cfg.icons.warning)
        self.warning.add_css_class("warning")
        self.warning.set_valign(Gtk.Align.CENTER)
        self.warning.set_visible(False)
        self.update_btn = Gtk.Button(
            icon_name=config.cfg.icons.update_content,
            tooltip_text=update_tooltip,
            valign=Gtk.Align.CENTER,
            visible=False,
        )
        self.update_btn.add_css_class("flat")
        self.update_btn.connect("clicked", lambda *_: on_update(self.filename))
        set_accessible_label(self.update_btn, update_tooltip)

        menu = Menu("row")
        if on_change_version is not None:
            menu.add_section(
                [
                    (
                        change_version_tooltip or "",
                        lambda: on_change_version(self.filename),
                    )
                ]
            )
        menu.add_section(
            [(delete_tooltip, lambda: on_delete(self.filename), True)]
        )
        self.menu_btn = menu.button(
            config.cfg.icons.menu, i18n.cfg.more_actions
        )

        suffix = Gtk.Box(
            spacing=config.cfg.layout.row_spacing,
            halign=Gtk.Align.END,
        )
        suffix.append(self.warning)
        suffix.append(self.update_btn)
        suffix.append(self.menu_btn)
        suffix.append(self.switch)
        self.row.add_suffix(suffix)

    def set_select_mode(self, active: bool) -> None:
        """Show selection checkbox or regular row controls."""
        self._select_mode = active
        self.check.set_visible(active)
        for widget in (self.update_btn, self.menu_btn, self.switch):
            widget.set_visible(not active)
        self._sync_update()

    def set_selected(self, selected: bool) -> None:
        """Update the checkbox without emitting selection callbacks."""
        self.check.handler_block(self._check_handler)
        self.check.set_active(selected)
        self.check.handler_unblock(self._check_handler)

    def set_compatibility(
        self, supported_version: str | None, tooltip: str | None
    ) -> None:
        """Show a warning icon when the file does not support the version."""
        self.warning.set_visible(bool(supported_version))
        self.warning.set_tooltip_text(tooltip if supported_version else None)
        self.row.set_tooltip_text(tooltip if supported_version else None)

    def set_update_available(self, available: bool) -> None:
        """Show and highlight the update button when a newer version exists."""
        self._update_available = available
        if available:
            self.update_btn.remove_css_class("flat")
            self.update_btn.add_css_class("suggested-action")
        else:
            self.update_btn.remove_css_class("suggested-action")
            self.update_btn.add_css_class("flat")
        self._sync_update()

    def _sync_update(self) -> None:
        """Keep the update button visible only while an update is available."""
        self.update_btn.set_visible(
            self._update_available and not self._select_mode
        )
