"""Sidebar, account button, instance page and bottom action bar."""

from __future__ import annotations

from collections.abc import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Pango", "1.0")

from gi.repository import Adw, Gtk, Pango  # noqa: E402

from modules import config  # noqa: E402
from modules.data import UserManager  # noqa: E402
from modules.utils import ask_name  # noqa: E402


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

        new_button = Gtk.Button(icon_name=config.cfg.icons.add, tooltip_text="New profile")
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
            row.add_prefix(Gtk.Image.new_from_icon_name(config.cfg.icons.folder))
            self.list.append(row)
            if name == previous:
                self.list.select_row(row)


class AccountButton(Gtk.MenuButton):
    """Header button with the account list."""

    def __init__(self, users: UserManager):
        super().__init__(tooltip_text="Account")
        self.users = users
        self.add_css_class("flat")
        self.avatar = Adw.Avatar(size=config.cfg.layout.avatar_header, show_initials=True)
        self.nick = Gtk.Label(max_width_chars=config.cfg.layout.nick_max_width, ellipsize=Pango.EllipsizeMode.END)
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
        box.set_size_request(config.cfg.layout.popover_width, -1)
        listing = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        listing.add_css_class("boxed-list")
        for name in self.users.names():
            listing.append(self._build_row(name))
        add_button = Gtk.Button(label="Add account", icon_name=config.cfg.icons.add)
        add_button.add_css_class("flat")
        add_button.connect("clicked", self._on_add)
        box.append(listing)
        box.append(add_button)
        return box

    def _build_row(self, name: str) -> Adw.ActionRow:
        active = name == self.users.active
        row = Adw.ActionRow(title=name)
        row.add_prefix(Adw.Avatar(size=config.cfg.layout.avatar_row, show_initials=True, text=name))
        if active:
            mark = Gtk.Image.new_from_icon_name(config.cfg.icons.check)
            mark.add_css_class("accent")
            row.add_suffix(mark)
        else:
            row.set_activatable(True)
            row.connect("activated", self._on_select, name)
        if len(self.users.users) > 1:
            remove = Gtk.Button(icon_name=config.cfg.icons.remove, tooltip_text="Remove", valign=Gtk.Align.CENTER)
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
            orientation=Gtk.Orientation.VERTICAL, spacing=config.cfg.layout.content_spacing,
            margin_top=config.cfg.layout.content_margin, margin_bottom=config.cfg.layout.content_margin,
            margin_start=12, margin_end=12,
        )
        self.loader = config.cfg.loaders.vanilla
        self.version: str | None = None
        self.install_id: str | None = None
        self.installed = False

        self.switcher = Adw.ToggleGroup(homogeneous=True, can_shrink=True, halign=Gtk.Align.CENTER)
        self.switcher.add_css_class("round")
        for loader_id, title in config.cfg.loaders.list:
            toggle = Adw.Toggle()
            toggle.set_name(loader_id)
            toggle.set_label(title)
            self.switcher.add(toggle)
        self.switcher.set_active_name(config.cfg.loaders.vanilla)
        self.switcher.connect("notify::active-name", self._on_loader_changed, on_change)

        # Без subtitle: загрузчик и так виден в переключателе
        self.version_row = Adw.ComboRow(title="Minecraft version")
        self.version_row.set_model(Gtk.StringList.new([]))
        self.version_row.set_expression(Gtk.PropertyExpression.new(Gtk.StringObject, None, "string"))
        self.version_row.set_enable_search(True)
        self.version_row.set_sensitive(False)
        self.version_row.connect("notify::selected", lambda *_: on_change())


        self.state_icon = Gtk.Image.new_from_icon_name(config.cfg.icons.download)
        self.state_label = Gtk.Label(xalign=1, ellipsize=Pango.EllipsizeMode.END, label="—")
        self.state_label.add_css_class("dim-label")
        self.state_row = Adw.ActionRow(title="Status")
        self.state_row.add_prefix(self.state_icon)
        self.state_row.add_suffix(self.state_label)

        self.mods_row = Adw.ExpanderRow(title="Mods")
        self.mods_row.set_icon_name(config.cfg.icons.mod)
        self.mods_row.set_visible(False)
        self._mod_rows: list[Adw.ActionRow] = []

        group = Adw.PreferencesGroup()
        group.add(self.version_row)
        group.add(self.state_row)
        group.add(self.mods_row)
        self.append(self.switcher)
        self.append(group)

    def _on_loader_changed(self, _group, _pspec, on_change: Callable) -> None:
        self.loader = self.switcher.get_active_name() or config.cfg.loaders.vanilla
        on_change()

    def set_versions(self, loader: str, versions: list[str], preferred: str | None) -> None:
        if loader != self.loader:
            return
        self.version_row.set_model(Gtk.StringList.new(versions))
        self.version_row.set_sensitive(bool(versions))
        if versions:
            self.version_row.set_selected(versions.index(preferred) if preferred in versions else 0)

    def set_state(self, version: str | None, install_id: str | None, installed: bool, loading: bool) -> None:
        self.version, self.install_id, self.installed = version, install_id, installed
        if loading:
            text, icon = "Loading versions…", config.cfg.icons.download
        elif not version:
            text, icon = "No version available", config.cfg.icons.download
        elif installed:
            text, icon = f"Ready to play · {install_id}", config.cfg.icons.check
        else:
            text, icon = f"Not installed · {install_id}", config.cfg.icons.download
        if self.state_label.get_text() != text:
            self.state_label.set_text(text)
        self.state_icon.set_from_icon_name(icon)
        self.state_label.remove_css_class("success")
        if installed and not loading:
            self.state_label.add_css_class("success")



    def set_mods(self, mods: list[tuple[str, bool]], on_toggle: Callable[[str], None]) -> None:
        """Update installed mods list in the expander row."""
        show = self.loader != config.cfg.loaders.vanilla
        self.mods_row.set_visible(show)
        if not show:
            return
        self.mods_row.set_subtitle(f"{len(mods)} installed" if mods else "No mods in mods folder")
        for row in self._mod_rows:
            self.mods_row.remove(row)
        self._mod_rows.clear()
        for filename, enabled in mods:
            display_name = filename.removesuffix(config.cfg.files.disabled_ext).removesuffix(config.cfg.files.mod_ext)
            row = Adw.ActionRow(title=display_name)
            switch = Gtk.Switch(active=enabled, valign=Gtk.Align.CENTER)
            switch.connect("state-set", lambda _sw, _state, fn=filename: (on_toggle(fn), False)[1])
            row.add_suffix(switch)
            self.mods_row.add_row(row)
            self._mod_rows.append(row)

class ActionBar(Gtk.Box):
    """Floating island: status, progress, folder and one primary action."""

    def __init__(self, on_folder: Callable, on_install: Callable, on_play: Callable):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.add_css_class("island")

        self.progress = Gtk.ProgressBar(visible=False)
        self.progress.add_css_class("osd")

        self.spinner = Adw.Spinner(visible=False, width_request=config.cfg.layout.spinner_size, height_request=config.cfg.layout.spinner_size)
        self.status = Gtk.Label(label="Ready", xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END)
        self.status.add_css_class("dim-label")

        self.folder = Gtk.Button(icon_name=config.cfg.icons.folder_open, tooltip_text="Open instance folder", valign=Gtk.Align.CENTER)
        self.folder.add_css_class("circular")
        self.install = Gtk.Button(label="Install", icon_name=config.cfg.icons.download)
        self.install.add_css_class("pill")
        self.install.add_css_class("suggested-action")
        self.play = Gtk.Button(label="Play", icon_name=config.cfg.icons.play, visible=False)
        self.play.add_css_class("pill")
        self.play.add_css_class("suggested-action")
        self.folder.connect("clicked", lambda *_: on_folder())
        self.install.connect("clicked", lambda *_: on_install())
        self.play.connect("clicked", lambda *_: on_play())

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=config.cfg.layout.bar_spacing, valign=Gtk.Align.CENTER)
        row.append(self.spinner)
        row.append(self.status)
        row.append(self.folder)
        row.append(self.install)
        row.append(self.play)
        self.append(self.progress)
        self.append(row)

    def set_ready(self, ready: bool) -> None:
        """Показывает «Play», если версия установлена, иначе «Install»."""
        self.play.set_visible(ready)
        self.install.set_visible(not ready)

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
