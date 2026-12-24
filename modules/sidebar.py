"""Profile sidebar widget."""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gdk, GdkPixbuf, GLib, Gtk  # noqa: E402

from modules import config, i18n  # noqa: E402
from modules.menu import Menu  # noqa: E402
from modules.responsive import responsive  # noqa: E402
from modules.utils import rounded_pixbuf, set_accessible_label  # noqa: E402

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
        on_folder: Callable[[str], None],
    ):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.service = service
        self.on_delete = on_delete
        self.on_rename = on_rename
        self.on_export = on_export
        self.on_folder = on_folder
        self._rows: dict[str, Adw.ActionRow] = {}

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

        self.search_entry = Gtk.SearchEntry(
            placeholder_text=i18n.cfg.search_profiles
        )
        set_accessible_label(self.search_entry, i18n.cfg.search_profiles)
        self.search_entry.connect("search-changed", self._filter)
        responsive.bind(
            self.search_entry,
            margin_top=config.cfg.layout.sidebar_search_margin,
            margin_end=config.cfg.layout.sidebar_search_margin,
            margin_start=config.cfg.layout.sidebar_search_margin,
        )

        self.new_btn = Gtk.Button(
            icon_name=config.cfg.icons.add,
            tooltip_text=i18n.cfg.new_profile,
        )
        self.new_btn.add_css_class("flat")
        set_accessible_label(self.new_btn, i18n.cfg.new_profile)
        self.new_btn.connect("clicked", lambda *_: on_new())

        self.header_title = Adw.WindowTitle(title=i18n.cfg.profiles)
        header = Adw.HeaderBar(title_widget=self.header_title)
        header.pack_end(self.new_btn)

        scroll = Gtk.ScrolledWindow(child=self.list, vexpand=True)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        body.append(self.search_entry)
        body.append(scroll)

        view = Adw.ToolbarView()
        view.add_top_bar(header)
        view.set_content(body)
        self.append(view)

    def selected(self) -> str | None:
        row = self.list.get_selected_row()
        return row.get_title() if row else None

    def reload(self, names: list[str], select: str | None = None) -> None:
        previous = select or self.selected()
        self.list.remove_all()
        self._rows.clear()
        for name in names:
            row = Adw.ActionRow(title=name)
            row.add_css_class("ellipsis")
            self._set_metadata(row, name)
            img = self._icon_image(self.service.icon(name))
            responsive.bind(
                img,
                pixel_size=config.cfg.layout.icon_size,
                margin_end=config.cfg.layout.icon_spacing,
            )
            row.add_prefix(img)
            row.add_suffix(self._actions_menu(name))
            self.list.append(row)
            self._rows[name] = row
            if name == previous:
                self.list.select_row(row)
        self.search_entry.set_visible(bool(names))
        self._filter(self.search_entry)

    def refresh_metadata(self, name: str | None) -> None:
        """Refresh loader and version subtitle of one profile row."""
        row = self._rows.get(name or "")
        if row is not None:
            self._set_metadata(row, name)

    def _set_metadata(self, row: Adw.ActionRow, name: str) -> None:
        loader_id = self.service.loader(name) or config.cfg.loaders.vanilla
        loader = loader_id
        for item in config.cfg.loaders.list:
            if item[0] == loader_id:
                loader = item[1]
                break
        version = self.service.version(name)
        row.set_subtitle(
            i18n.t("profile_meta_version", loader=loader, version=version)
            if version
            else i18n.t("profile_meta", loader=loader)
        )

    def _filter(self, entry: Gtk.SearchEntry) -> None:
        """Show only profiles matching the search query."""
        query = entry.get_text().strip().lower()
        for name, row in self._rows.items():
            row.set_visible(not query or query in name.lower())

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

    def _actions_menu(self, name: str) -> Gtk.MenuButton:
        """Build the profile actions menu."""
        menu = Menu("profile")
        menu.add_section([(i18n.cfg.open_folder, lambda: self.on_folder(name))])
        menu.add_section(
            [
                (i18n.cfg.export_profile, lambda: self.on_export(name)),
                (i18n.cfg.rename, lambda: self.on_rename(name)),
            ]
        )
        menu.add_section(
            [(i18n.cfg.delete, lambda: self.on_delete(name), True)]
        )
        return menu.button(config.cfg.icons.menu, i18n.cfg.profile_actions)

    def apply_labels(self) -> None:
        self.header_title.set_title(i18n.cfg.profiles)
        self.new_btn.set_tooltip_text(i18n.cfg.new_profile)
        set_accessible_label(self.new_btn, i18n.cfg.new_profile)
        self.placeholder.set_label(i18n.cfg.no_profiles)
        self.search_entry.set_placeholder_text(i18n.cfg.search_profiles)
        set_accessible_label(self.search_entry, i18n.cfg.search_profiles)
