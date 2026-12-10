"""Sidebar, account button, instance page and bottom action bar."""

from __future__ import annotations

from collections.abc import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Pango", "1.0")

from gi.repository import Adw, Gtk, Pango

from modules.config import (
    AVATAR_HEADER,
    AVATAR_ROW,
    BAR_SPACING,
    CONTENT_MARGIN,
    CONTENT_SPACING,
    ICON_ADD,
    ICON_CHECK,
    ICON_DOWNLOAD,
    ICON_FOLDER,
    ICON_FOLDER_OPEN,
    ICON_PLAY,
    ICON_REMOVE,
    LOADER_NAMES,
    LOADERS,
    NICK_MAX_WIDTH,
    POPOVER_WIDTH,
    SPINNER_SIZE,
    VANILLA,
)
from modules.data import UserManager
from modules.utils import ask_name


class ProfileSidebar(Gtk.Box):
    """List of instances."""

    def __init__(self, on_selected: Callable, on_new: Callable):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.BROWSE, activate_on_single_click=True)
        self.list.add_css_class("navigation-sidebar")
        placeholder = Gtk.Label(label="No profiles yet", margin_top=24, margin_bottom=24)
        placeholder.add_css_class("dim-label")
        self.list.set_placeholder(placeholder)
        self.list.connect("selected-rows-changed", lambda *_: on_selected())

        new_button = Gtk.Button(icon_name=ICON_ADD, tooltip_text="New profile")
        new_button.add_css_class("flat")
        new_button.connect("clicked", lambda *_: on_new())
        header = Adw.HeaderBar(title_widget=Adw.WindowTitle(title="Profiles"))
        header.pack_end(new_button)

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
            row.add_prefix(Gtk.Image.new_from_icon_name(ICON_FOLDER))
            self.list.append(row)
            if name == previous:
                self.list.select_row(row)


class AccountButton(Gtk.MenuButton):
    """Header button with the account list."""

    def __init__(self, users: UserManager):
        super().__init__(tooltip_text="Account")
        self.users = users
        self.add_css_class("flat")
        self.avatar = Adw.Avatar(size=AVATAR_HEADER, show_initials=True)
        self.nick = Gtk.Label(max_width_chars=NICK_MAX_WIDTH, ellipsize=Pango.EllipsizeMode.END)
        child = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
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
            orientation=Gtk.Orientation.VERTICAL, spacing=6,
            margin_top=6, margin_bottom=6, margin_start=6, margin_end=6,
        )
        box.set_size_request(POPOVER_WIDTH, -1)
        listing = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        listing.add_css_class("boxed-list")
        for name in self.users.names():
            listing.append(self._build_row(name))
        add_button = Gtk.Button(label="Add account", icon_name=ICON_ADD)
        add_button.add_css_class("flat")
        add_button.connect("clicked", self._on_add)
        box.append(listing)
        box.append(add_button)
        return box

    def _build_row(self, name: str) -> Adw.ActionRow:
        active = name == self.users.active
        row = Adw.ActionRow(title=name)
        row.add_prefix(Adw.Avatar(size=AVATAR_ROW, show_initials=True, text=name))
        if active:
            mark = Gtk.Image.new_from_icon_name(ICON_CHECK)
            mark.add_css_class("accent")
            row.add_suffix(mark)
        else:
            row.set_activatable(True)
            row.connect("activated", self._on_select, name)
        if len(self.users.users) > 1:
            remove = Gtk.Button(icon_name=ICON_REMOVE, tooltip_text="Remove", valign=Gtk.Align.CENTER)
            remove.add_css_class("flat")
            remove.connect("clicked", self._on_remove, name)
            row.add_suffix(remove)
        return row

    def _on_select(self, _row, name: str) -> None:
        self.users.select(name)
        self.refresh()
        self.popdown()

    def _on_remove(self, _button, name: str) -> None:
        self.users.remove(name)
        self.refresh()
        self.popover.set_child(self._build_list())

    def _on_add(self, _button) -> None:
        self.popdown()
        ask_name(
            self, "Add account", "Offline nickname used to launch the game.", "Add",
            lambda name: bool(name) and name not in self.users.names(),
            self._accept_new,
        )

    def _accept_new(self, name: str) -> None:
        self.users.add(name)
        self.refresh()


class InstancePage(Gtk.Box):
    """Loader, version and installed state of one instance."""

    def __init__(self, on_change: Callable):
        super().__init__(
            orientation=Gtk.Orientation.VERTICAL, spacing=CONTENT_SPACING,
            margin_top=CONTENT_MARGIN, margin_bottom=CONTENT_MARGIN,
            margin_start=12, margin_end=12,
        )
        self.loader = VANILLA
        self.version: str | None = None
        self.install_id: str | None = None
        self.installed = False

        self.switcher = Adw.ToggleGroup(homogeneous=True, can_shrink=True, halign=Gtk.Align.CENTER)
        self.switcher.add_css_class("round")
        for loader_id, title in LOADERS:
            toggle = Adw.Toggle()
            toggle.set_name(loader_id)
            toggle.set_label(title)
            self.switcher.add(toggle)
        self.switcher.set_active_name(VANILLA)
        self.switcher.connect("notify::active-name", self._on_loader_changed, on_change)

        self.version_row = Adw.ComboRow(title="Minecraft version", subtitle="Loading…")
        self.version_row.set_model(Gtk.StringList.new([]))
        self.version_row.set_expression(Gtk.PropertyExpression.new(Gtk.StringObject, None, "string"))
        self.version_row.set_enable_search(True)
        self.version_row.set_sensitive(False)
        self.version_row.connect("notify::selected", lambda *_: on_change())

        self.state_row = Adw.ActionRow(title="Status", subtitle="—")
        self.state_row.add_css_class("property")
        self.state_icon = Gtk.Image.new_from_icon_name(ICON_DOWNLOAD)
        self.state_row.add_prefix(self.state_icon)

        group = Adw.PreferencesGroup()
        group.add(self.version_row)
        group.add(self.state_row)
        self.append(self.switcher)
        self.append(group)

    def _on_loader_changed(self, _group, _pspec, on_change: Callable) -> None:
        self.loader = self.switcher.get_active_name() or VANILLA
        on_change()

    def set_versions(self, loader: str, versions: list[str], preferred: str | None) -> None:
        if loader != self.loader:
            return
        self.version_row.set_model(Gtk.StringList.new(versions))
        self.version_row.set_sensitive(bool(versions))
        index = versions.index(preferred) if preferred in versions else 0
        if versions:
            self.version_row.set_selected(index)

    def set_state(self, version: str | None, install_id: str | None, installed: bool, loading: bool) -> None:
        self.version, self.install_id, self.installed = version, install_id, installed
        if loading:
            text, icon = "Loading versions…", ICON_DOWNLOAD
        elif not version:
            text, icon = "No version available", ICON_DOWNLOAD
        elif installed:
            text, icon = f"Ready to play · {install_id}", ICON_CHECK
        else:
            text, icon = f"Not installed · {install_id}", ICON_DOWNLOAD
        self.state_row.set_subtitle(text)
        self.state_icon.set_from_icon_name(icon)
        self.version_row.set_subtitle(LOADER_NAMES[self.loader])


class ActionBar(Gtk.Box):
    """Bottom bar: progress, status, folder, install and play buttons."""

    def __init__(self, on_folder: Callable, on_install: Callable, on_play: Callable):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.add_css_class("toolbar")
        self.progress = Gtk.ProgressBar(visible=False, margin_start=12, margin_end=12)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=BAR_SPACING,
                      margin_start=6, margin_end=6, margin_top=6, margin_bottom=6)

        self.spinner = Adw.Spinner(visible=False, width_request=SPINNER_SIZE, height_request=SPINNER_SIZE)
        self.status = Gtk.Label(label="Ready", xalign=0, hexpand=True)
        self.status.set_ellipsize(Pango.EllipsizeMode.END)
        self.status.add_css_class("caption")
        text_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, valign=Gtk.Align.CENTER)
        text_box.append(self.spinner)
        text_box.append(self.status)

        self.folder = Gtk.Button(icon_name=ICON_FOLDER_OPEN, tooltip_text="Open instance folder")
        self.folder.add_css_class("flat")
        self.install = Gtk.Button(label="Install", icon_name=ICON_DOWNLOAD)
        self.install.add_css_class("pill")
        self.play = Gtk.Button(label="Play", icon_name=ICON_PLAY)
        self.play.add_css_class("pill")
        self.play.add_css_class("suggested-action")
        self.folder.connect("clicked", lambda *_: on_folder())
        self.install.connect("clicked", lambda *_: on_install())
        self.play.connect("clicked", lambda *_: on_play())

        row.append(text_box)
        row.append(self.folder)
        row.append(self.install)
        row.append(self.play)
        self.append(self.progress)
        self.append(row)

    def set_status(self, text: str) -> None:
        self.status.set_text(text)

    def set_busy(self, busy: bool, with_progress: bool) -> None:
        self.spinner.set_visible(busy)
        self.progress.set_visible(busy and with_progress)
        if busy and with_progress:
            self.progress.set_fraction(0.0)

    def set_progress(self, value: int, maximum: int) -> None:
        self.progress.set_fraction(value / maximum if maximum > 0 else 0.0)
