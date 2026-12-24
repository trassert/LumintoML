"""Bottom action bar widget."""

from __future__ import annotations

from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Pango", "1.0")

from gi.repository import Adw, Gtk, Pango  # noqa: E402

from modules import config, i18n  # noqa: E402
from modules.responsive import responsive  # noqa: E402
from modules.utils import set_accessible_label  # noqa: E402

if TYPE_CHECKING:
    from collections.abc import Callable


class ActionBar(Gtk.Overlay):
    """Floating island: status, progress, folder and one primary action."""

    def __init__(
        self, on_folder: Callable, on_install: Callable, on_play: Callable
    ):
        super().__init__()
        self.island = Gtk.Box()
        self.island.add_css_class("island")
        responsive.bind(self.island, spacing=config.cfg.layout.row_spacing)

        self.progress = Gtk.ProgressBar(visible=False)
        self.progress.add_css_class("island-progress")
        self.progress.set_halign(Gtk.Align.FILL)
        self.progress.set_valign(Gtk.Align.END)
        responsive.bind(
            self.progress,
            margin_start=config.cfg.layout.island_progress_inset,
            margin_end=config.cfg.layout.island_progress_inset,
            margin_bottom=config.cfg.layout.island_progress_inset,
        )

        self.spinner = Adw.Spinner(visible=False)
        responsive.bind(
            self.spinner,
            width_request=config.cfg.layout.spinner_size,
            height_request=config.cfg.layout.spinner_size,
        )
        self.status = Gtk.Label(
            label=i18n.cfg.ready,
            xalign=0,
            hexpand=True,
            ellipsize=Pango.EllipsizeMode.END,
        )
        self.status.add_css_class("dim-label")

        self.folder = Gtk.Button(
            icon_name=config.cfg.icons.folder_open,
            tooltip_text=i18n.cfg.open_folder,
            valign=Gtk.Align.CENTER,
        )
        self.folder.add_css_class("circular")
        set_accessible_label(self.folder, i18n.cfg.open_folder)

        self.install = Gtk.Button(
            label=i18n.cfg.install, icon_name=config.cfg.icons.download
        )
        self.install.add_css_class("pill")
        self.install.add_css_class("suggested-action")

        self.play = Gtk.Button(
            label=i18n.cfg.play,
            icon_name=config.cfg.icons.play,
            visible=False,
        )
        self.play.add_css_class("pill")
        self.play.add_css_class("suggested-action")

        self.folder.connect("clicked", lambda *_: on_folder())
        self.install.connect("clicked", lambda *_: on_install())
        self.play.connect("clicked", lambda *_: on_play())

        row = Gtk.Box(
            spacing=config.cfg.layout.bar_spacing, valign=Gtk.Align.CENTER
        )
        responsive.bind(row, spacing=config.cfg.layout.bar_spacing)
        row.append(self.spinner)
        row.append(self.status)
        row.append(self.folder)
        row.append(self.install)
        row.append(self.play)

        self.island.append(row)
        self.set_child(self.island)
        self.add_overlay(self.progress)

    def set_ready(self, ready: bool) -> None:
        self.play.set_visible(ready)
        self.install.set_visible(not ready)

    def apply_labels(self) -> None:
        self.folder.set_tooltip_text(i18n.cfg.open_folder)
        set_accessible_label(self.folder, i18n.cfg.open_folder)
        self.install.set_label(i18n.cfg.install)
        self.play.set_label(i18n.cfg.play)

    def set_status(self, text: str) -> None:
        if self.status.get_text() != text:
            self.status.set_text(text)

    def set_busy(self, busy: bool, with_progress: bool) -> None:
        self.spinner.set_visible(busy)
        self.progress.set_visible(busy and with_progress)
        if busy and with_progress:
            self.progress.set_fraction(0.0)

    def set_progress(self, value: int, maximum: int) -> None:
        self.progress.set_fraction(value / maximum if maximum > 0 else 0.0)
