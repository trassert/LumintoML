"""Profile sidebar widget."""

from __future__ import annotations

from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gdk, GdkPixbuf, Gtk  # noqa: E402

from modules import config  # noqa: E402

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from modules.data import MinecraftService


class ProfileSidebar(Gtk.Box):
    """List of instances."""

    def __init__(
        self,
        service: MinecraftService,
        on_selected: Callable,
        on_new: Callable,
        on_delete: Callable[[str], None],
        on_rename: Callable[[str], None],
    ):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.service = service
        self.on_delete = on_delete
        self.on_rename = on_rename

        self.list = Gtk.ListBox(
            selection_mode=Gtk.SelectionMode.BROWSE,
            activate_on_single_click=True,
        )
        self.list.add_css_class("navigation-sidebar")
        placeholder = Gtk.Label(
            label="No profiles yet", margin_top=24, margin_bottom=24
        )
        placeholder.add_css_class("dim-label")
        self.list.set_placeholder(placeholder)
        self.list.connect("selected-rows-changed", lambda *_: on_selected())

        new_btn = Gtk.Button(
            icon_name=config.cfg.icons.add, tooltip_text="New profile"
        )
        new_btn.add_css_class("flat")
        new_btn.connect("clicked", lambda *_: on_new())

        header = Adw.HeaderBar(title_widget=Adw.WindowTitle(title="Profiles"))
        header.pack_end(new_btn)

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
            icon_path = self.service.get_profile_icon(name)
            img = (
                self._create_icon_image(icon_path)
                if icon_path
                else Gtk.Image.new_from_icon_name(config.cfg.icons.folder)
            )
            img.set_margin_end(6)
            row.add_prefix(img)
            row.add_suffix(self._actions_menu(name))
            self.list.append(row)
            if name == previous:
                self.list.select_row(row)

    def _create_icon_image(self, icon_path: Path) -> Gtk.Image:
        pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(
            str(icon_path),
            config.cfg.layout.icon_size,
            config.cfg.layout.icon_size,
            False,
        )
        img = Gtk.Image.new_from_paintable(Gdk.Texture.new_for_pixbuf(pix))
        img.set_pixel_size(config.cfg.layout.icon_size)
        return img

    def _actions_menu(self, name: str) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        popover = Gtk.Popover(child=box)
        for label, cb in (
            ("Rename", self.on_rename),
            ("Delete", self.on_delete),
        ):
            btn = Gtk.Button(label=label)
            btn.add_css_class("flat")
            btn.connect(
                "clicked", lambda *_, c=cb, p=popover: (c(name), p.popdown())
            )
            box.append(btn)

        menu_btn = Gtk.MenuButton(
            icon_name=config.cfg.icons.menu,
            tooltip_text="Profile actions",
            valign=Gtk.Align.CENTER,
        )
        menu_btn.add_css_class("flat")
        menu_btn.set_popover(popover)
        return menu_btn
