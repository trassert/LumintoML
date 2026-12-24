"""Profile sidebar widget."""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gdk, GdkPixbuf, GLib, Gtk  # noqa: E402

from modules import config, i18n  # noqa: E402
from modules.responsive import responsive  # noqa: E402
from modules.utils import rounded_pixbuf  # noqa: E402

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from modules.minecraft_service import ProfileService


class ProfileSidebar(Gtk.Box):
    """List of instances."""

    def __init__(
        self,
        service: ProfileService,
        on_selected: Callable,
        on_new: Callable,
        on_delete: Callable[[str], None],
        on_rename: Callable[[str], None],
        on_export: Callable[[str], None],
    ):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.service = service
        self.on_delete = on_delete
        self.on_rename = on_rename
        self.on_export = on_export

        self.list = Gtk.ListBox(
            selection_mode=Gtk.SelectionMode.BROWSE,
            activate_on_single_click=True,
        )
        self.list.add_css_class("navigation-sidebar")
        self.placeholder = Gtk.Label(
            label=i18n.cfg.no_profiles,
            margin_top=config.cfg.layout.content_margin,
            margin_bottom=config.cfg.layout.content_margin,
        )
        self.placeholder.add_css_class("dim-label")
        responsive.bind(
            self.placeholder,
            margin_top=config.cfg.layout.content_margin,
            margin_bottom=config.cfg.layout.content_margin,
        )
        self.list.set_placeholder(self.placeholder)
        self.list.connect("selected-rows-changed", lambda *_: on_selected())

        self.new_btn = Gtk.Button(
            icon_name=config.cfg.icons.add, tooltip_text=i18n.cfg.new_profile
        )
        self.new_btn.add_css_class("flat")
        self.new_btn.connect("clicked", lambda *_: on_new())

        self.header_title = Adw.WindowTitle(title=i18n.cfg.profiles)
        header = Adw.HeaderBar(title_widget=self.header_title)
        header.pack_end(self.new_btn)

        view = Adw.ToolbarView()
        view.add_top_bar(header)
        view.set_content(Gtk.ScrolledWindow(child=self.list, vexpand=True))
        self.append(view)

    def selected(self) -> str | None:
        row = self.list.get_selected_row()
        return row.get_title() if row else None

    def reload(self, names: list[str], select: str | None = None) -> None:
        previous = select or self.selected()
        self.list.remove_all()
        for name in names:
            row = Adw.ActionRow(title=name)
            row.add_css_class("ellipsis")
            img = self._icon_image(self.service.icon(name))
            responsive.bind(
                img,
                pixel_size=config.cfg.layout.icon_size,
                margin_end=config.cfg.layout.icon_spacing,
            )
            row.add_prefix(img)
            row.add_suffix(self._actions_menu(name))
            self.list.append(row)
            if name == previous:
                self.list.select_row(row)

    def _icon_image(self, icon_path: Path | None) -> Gtk.Image:
        """Load a profile icon, falling back to the folder icon."""
        if icon_path is not None:
            with contextlib.suppress(GLib.Error):
                return self._create_icon_image(icon_path)
        return Gtk.Image.new_from_icon_name(config.cfg.icons.folder)

    def _create_icon_image(self, icon_path: Path) -> Gtk.Image:
        """Create an icon widget from a profile icon file."""
        size = responsive.max_scaled(config.cfg.layout.icon_size)
        pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(
            str(icon_path), size, size, False
        )
        pix = rounded_pixbuf(
            pix, responsive.max_scaled(config.cfg.layout.icon_radius)
        )
        return Gtk.Image.new_from_paintable(Gdk.Texture.new_for_pixbuf(pix))

    def _actions_menu(self, name: str) -> Gtk.Widget:
        box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=config.cfg.layout.list_spacing,
        )
        popover = Gtk.Popover(child=box)
        for label, cb in (
            (i18n.cfg.export_profile, self.on_export),
            (i18n.cfg.rename, self.on_rename),
            (i18n.cfg.delete, self.on_delete),
        ):
            btn = Gtk.Button(label=label)
            btn.add_css_class("flat")
            btn.connect(
                "clicked", lambda *_, c=cb, p=popover: (c(name), p.popdown())
            )
            box.append(btn)

        menu_btn = Gtk.MenuButton(
            icon_name=config.cfg.icons.menu,
            tooltip_text=i18n.cfg.profile_actions,
            valign=Gtk.Align.CENTER,
        )
        menu_btn.add_css_class("flat")
        menu_btn.set_popover(popover)
        return menu_btn

    def apply_labels(self) -> None:
        self.header_title.set_title(i18n.cfg.profiles)
        self.new_btn.set_tooltip_text(i18n.cfg.new_profile)
        self.placeholder.set_label(i18n.cfg.no_profiles)
