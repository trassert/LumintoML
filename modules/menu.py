"""Popover menu builder for grouped row actions."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")

from gi.repository import Gtk  # noqa: E402

from modules import config  # noqa: E402
from modules.responsive import responsive  # noqa: E402
from modules.utils import set_accessible_label  # noqa: E402


class Menu:
    """Build a popover menu button with labeled action sections."""

    def __init__(self, _prefix: str = "menu"):
        self._sections: list[list[tuple]] = []
        self._popover: Gtk.Popover | None = None
        self._content: Gtk.Box | None = None

    def reset(self) -> None:
        """Clear all sections so labels can be rebuilt for a new locale."""
        self._sections.clear()
        self._rebuild()

    def add_section(self, items: list[tuple]) -> None:
        """Append a menu section with label and callback entries."""
        self._sections.append(items)
        self._rebuild()

    def button(self, icon_name: str, tooltip: str) -> Gtk.MenuButton:
        """Create a menu button bound to the collected sections."""
        button = Gtk.MenuButton(
            icon_name=icon_name,
            tooltip_text=tooltip,
            valign=Gtk.Align.CENTER,
        )
        button.add_css_class("flat")
        self._popover = Gtk.Popover()
        self._content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        responsive.bind(
            self._content,
            spacing=config.cfg.layout.list_spacing,
            margin_top=config.cfg.layout.popover_margin,
            margin_bottom=config.cfg.layout.popover_margin,
            margin_start=config.cfg.layout.popover_margin,
            margin_end=config.cfg.layout.popover_margin,
            width_request=config.cfg.layout.menu_width,
        )
        self._popover.set_child(self._content)
        button.set_popover(self._popover)
        set_accessible_label(button, tooltip)
        self._rebuild()
        return button

    def _rebuild(self) -> None:
        """Recreate popover controls for the current sections."""
        if self._content is None:
            return
        child = self._content.get_first_child()
        while child is not None:
            next_child = child.get_next_sibling()
            child.unparent()
            child = next_child
        for index, section in enumerate(self._sections):
            if index:
                self._content.append(
                    Gtk.Separator(margin_top=config.cfg.layout.list_spacing)
                )
            for item in section:
                label, callback = item[0], item[1]
                destructive = len(item) > 2 and bool(item[2])
                button = Gtk.Button(label=label)
                button.add_css_class(
                    "destructive-action" if destructive else "flat"
                )
                button.set_halign(Gtk.Align.FILL)
                button.connect(
                    "clicked",
                    lambda *_args, handler=callback: (
                        self._popover.popdown(),
                        handler(),
                    ),
                )
                self._content.append(button)
