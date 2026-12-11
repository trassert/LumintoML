"""Sidebar, account button, instance page and bottom action bar."""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Pango", "1.0")

from gi.repository import Adw, GLib, Gtk, Pango  # noqa: E402

from modules import config  # noqa: E402
from modules.modrinth import ModrinthError  # noqa: E402
from modules.utils import ask_name, pixbuf_from_bytes, run_async  # noqa: E402

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from modules.data import MinecraftService, UserManager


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
        from gi.repository import Gdk, GdkPixbuf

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


class AccountButton(Gtk.MenuButton):
    """Header button with the account list."""

    def __init__(self, users: UserManager):
        super().__init__(tooltip_text="Account")
        self.users = users
        self.add_css_class("flat")

        self.avatar = Adw.Avatar(
            size=config.cfg.layout.avatar_header, show_initials=True
        )
        self.nick = Gtk.Label(
            max_width_chars=config.cfg.layout.nick_max_width,
            ellipsize=Pango.EllipsizeMode.END,
        )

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
            orientation=Gtk.Orientation.VERTICAL,
            spacing=6,
            margin_top=6,
            margin_start=6,
            margin_end=6,
        )
        box.set_size_request(config.cfg.layout.popover_width, -1)

        listing = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        listing.add_css_class("boxed-list")
        for name in self.users.names():
            listing.append(self._build_row(name))

        add_btn = Gtk.Button(
            label="Add account", icon_name=config.cfg.icons.add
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
                size=config.cfg.layout.avatar_row, show_initials=True, text=name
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
                tooltip_text="Remove",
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
            "Add account",
            "Offline nickname used to launch the game.",
            "Add",
            lambda n: bool(n) and n not in self.users.names(),
            self._accept_new,
        )

    def _accept_new(self, name: str) -> None:
        self.users.add(name)
        self.refresh()


class _ModrinthSearchBase(Adw.Window):
    """Base class for Modrinth search dialogs with pagination and debounce."""

    def __init__(
        self, parent: Gtk.Widget, title: str, service: MinecraftService
    ):
        super().__init__(
            transient_for=parent,
            title=title,
            modal=True,
            default_width=520,
            default_height=640,
        )
        self.service = service
        self.modrinth = service.modrinth
        self.offset = 0
        self.query = ""
        self.total_hits = 0
        self._search_timer_id: int | None = None
        self._request = 0

        self.search_entry = Gtk.SearchEntry(placeholder_text=f"Search {title}…")
        self.search_entry.connect("search-changed", self._on_search)

        self.list_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.list_box.add_css_class("boxed-list")
        self.scroll = Gtk.ScrolledWindow(child=self.list_box, vexpand=True)
        self.scroll.add_css_class("search-scroll")

        self.prev_btn = Gtk.Button(label="Previous", sensitive=False)
        self.next_btn = Gtk.Button(label="Next", sensitive=False)
        self.prev_btn.connect(
            "clicked",
            lambda *_: self._change_page(-config.cfg.modrinth.search_limit),
        )
        self.next_btn.connect(
            "clicked",
            lambda *_: self._change_page(config.cfg.modrinth.search_limit),
        )

        paginator = Gtk.Box(
            spacing=config.cfg.layout.paginator_spacing,
            halign=Gtk.Align.CENTER,
            margin_top=6,
        )
        paginator.append(self.prev_btn)
        paginator.append(self.next_btn)

        self.box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=12,
            margin_top=12,
            margin_bottom=12,
            margin_start=12,
            margin_end=12,
        )
        self.box.append(self.search_entry)
        # Filters should be inserted here by subclasses before scroll
        self.box.append(self.scroll)
        self.box.append(paginator)

        content = Adw.ToolbarView()
        content.add_top_bar(
            Adw.HeaderBar(title_widget=Adw.WindowTitle(title=title))
        )
        content.set_content(self.box)
        self.set_content(content)

    def _on_search(self, entry: Gtk.SearchEntry) -> None:
        self.query = entry.get_text()
        self.offset = 0
        if self._search_timer_id is not None:
            GLib.source_remove(self._search_timer_id)
        self._search_timer_id = GLib.timeout_add(300, self._trigger_search)

    def _trigger_search(self) -> bool:
        self._search_timer_id = None
        self._do_search()
        return False

    def _change_page(self, delta: int) -> None:
        self.offset = max(0, self.offset + delta)
        self._do_search()

    def _do_search(self) -> None:
        self._request += 1
        req = self._request
        run_async(
            lambda o=self.offset: self._fetch(o),
            lambda data, err: (
                self._populate(data) if data and req == self._request else None
            ),
        )

    def _fetch(self, offset: int):
        raise NotImplementedError

    def _populate(self, data: dict) -> None:
        hits = data.get("hits", [])
        self.total_hits = data.get("total_hits", 0)
        self.prev_btn.set_sensitive(self.offset > 0)
        self.next_btn.set_sensitive(
            self.offset + config.cfg.modrinth.search_limit < self.total_hits
        )
        self.list_box.remove_all()
        for hit in hits:
            self._add_hit_row(hit)

    def _add_hit_row(self, hit: dict) -> None:
        raise NotImplementedError

    def _load_icon_async(self, url: str | None, image: Gtk.Image) -> None:
        if not url:
            return
        run_async(
            lambda u=url: pixbuf_from_bytes(self.modrinth.fetch(u)),
            lambda pb, _: image.set_from_pixbuf(pb) if pb else None,
        )


class ModrinthDialog(_ModrinthSearchBase):
    """Mod search and install dialog."""

    def __init__(
        self,
        parent: Gtk.Widget,
        profile: str,
        loader: str,
        version: str,
        service: MinecraftService,
        on_installed: Callable[[], None],
    ):
        super().__init__(parent, "Browse Mods", service)
        self.profile = profile
        self.loader = loader
        self.version = version
        self.on_installed = on_installed
        self.search_entry.set_placeholder_text(
            f"Search Modrinth ({loader.capitalize()} {version})…"
        )
        self._do_search()

    def _fetch(self, offset: int):
        return self.modrinth.search(
            self.query, self.loader, self.version, offset
        )

    def _add_hit_row(self, hit: dict) -> None:
        title = GLib.markup_escape_text(hit.get("title", ""))
        desc = GLib.markup_escape_text(hit.get("description", ""))
        row = Adw.ExpanderRow(title=title, subtitle=desc)

        img = Gtk.Image.new_from_icon_name(config.cfg.icons.mod)
        row.add_prefix(img)
        self._load_icon_async(hit.get("icon_url"), img)

        author = GLib.markup_escape_text(hit.get("author", "Unknown"))
        downloads = hit.get("downloads", 0)
        details = Adw.ActionRow(
            title=f"Author: {author}", subtitle=f"Downloads: {downloads:,}"
        )
        row.add_row(details)

        install_btn = Gtk.Button(
            icon_name=config.cfg.icons.download,
            tooltip_text="Install mod",
            valign=Gtk.Align.CENTER,
        )
        install_btn.add_css_class("flat")
        install_btn.connect(
            "clicked", lambda _, pid=hit["project_id"]: self._install(pid)
        )
        row.add_suffix(install_btn)
        self.list_box.append(row)

    def _install(self, project_id: str) -> None:
        run_async(
            lambda: self.service.download_mod(
                self.profile, project_id, self.loader, self.version
            ),
            lambda _, err: (
                (self.on_installed(), self.close()) if not err else None
            ),
        )


class InstancePage(Gtk.Box):
    """Loader, version and installed state of one instance."""

    def __init__(
        self,
        on_version_changed: Callable,
        on_loader_changed: Callable,
        on_add_mod: Callable,
        on_delete_mod: Callable[[str], None],
    ):
        super().__init__(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=config.cfg.layout.content_spacing,
            margin_top=config.cfg.layout.content_margin,
            margin_bottom=config.cfg.layout.content_margin,
            margin_start=12,
            margin_end=12,
        )
        self.loader = config.cfg.loaders.vanilla
        self.version: str | None = None
        self.install_id: str | None = None
        self.installed = False
        self.on_loader_changed = on_loader_changed
        self.on_version_changed = on_version_changed
        self.on_add_mod = on_add_mod
        self.on_delete_mod = on_delete_mod
        self._current_mods_sig: tuple = ()

        self.switcher = Adw.ToggleGroup(
            homogeneous=True, can_shrink=True, halign=Gtk.Align.CENTER
        )
        self.switcher.add_css_class("round")
        for lid, title in config.cfg.loaders.list:
            t = Adw.Toggle()
            t.set_name(lid)
            t.set_label(title)
            self.switcher.add(t)
        self.switcher.set_active_name(config.cfg.loaders.vanilla)
        self.switcher.connect(
            "notify::active-name", lambda *_: self._on_loader_changed()
        )

        self.version_row = Adw.ComboRow(title="Minecraft version")
        self.version_row.set_model(Gtk.StringList.new([]))
        self.version_row.set_expression(
            Gtk.PropertyExpression.new(Gtk.StringObject, None, "string")
        )
        self.version_row.set_enable_search(True)
        self.version_row.set_sensitive(False)
        self.version_row.connect(
            "notify::selected", lambda *_: self.on_version_changed()
        )

        self.state_icon = Gtk.Image.new_from_icon_name(
            config.cfg.icons.download
        )
        self.state_label = Gtk.Label(
            xalign=1, ellipsize=Pango.EllipsizeMode.END, label="—"
        )
        self.state_label.add_css_class("dim-label")
        self.state_row = Adw.ActionRow(title="Status")
        self.state_row.add_prefix(self.state_icon)
        self.state_row.add_suffix(self.state_label)

        self.mods_row = Adw.ExpanderRow(title="Mods", visible=False)
        self.mods_row.set_icon_name(config.cfg.icons.mod)
        self.add_mod_btn = Gtk.Button(
            icon_name=config.cfg.icons.add,
            tooltip_text="Add mod from Modrinth",
            valign=Gtk.Align.CENTER,
        )
        self.add_mod_btn.add_css_class("flat")
        self.add_mod_btn.connect("clicked", lambda *_: self.on_add_mod())
        self.mods_row.add_suffix(self.add_mod_btn)
        self._mod_rows: list[Adw.ActionRow] = []

        group = Adw.PreferencesGroup()
        group.add(self.version_row)
        group.add(self.state_row)
        group.add(self.mods_row)
        self.append(self.switcher)
        self.append(group)

    def set_loader(self, loader: str) -> None:
        self.switcher.set_active_name(loader)

    def _on_loader_changed(self) -> None:
        self.loader = (
            self.switcher.get_active_name() or config.cfg.loaders.vanilla
        )
        self.on_loader_changed()

    def set_versions(
        self, loader: str, versions: list[str], preferred: str | None
    ) -> None:
        if loader != self.loader:
            return
        model = Gtk.StringList.new(versions)
        self.version_row.set_model(model)
        self.version_row.set_sensitive(bool(versions))
        if versions:
            idx = versions.index(preferred) if preferred in versions else 0
            self.version_row.set_selected(idx)

    def set_state(
        self,
        version: str | None,
        install_id: str | None,
        installed: bool,
        loading: bool,
    ) -> None:
        self.version, self.install_id, self.installed = (
            version,
            install_id,
            installed,
        )
        if loading:
            text, icon = "Loading versions…", config.cfg.icons.download
        elif not version:
            text, icon = "No version available", config.cfg.icons.download
        elif installed:
            text, icon = f"Ready to play · {install_id}", config.cfg.icons.check
        else:
            text, icon = (
                f"Not installed · {install_id}",
                config.cfg.icons.download,
            )

        if self.state_label.get_text() != text:
            self.state_label.set_text(text)
        self.state_icon.set_from_icon_name(icon)
        self.state_label.remove_css_class("success")
        if installed and not loading:
            self.state_label.add_css_class("success")

    def set_mods(
        self, mods: list[dict], on_toggle: Callable[[str], None]
    ) -> None:
        show = self.loader != config.cfg.loaders.vanilla
        self.mods_row.set_visible(show)
        if not show:
            return

        sig = tuple((m["filename"], m["enabled"]) for m in mods)
        if sig == self._current_mods_sig:
            return
        self._current_mods_sig = sig

        self.mods_row.set_subtitle(
            f"{len(mods)} installed" if mods else "No mods in mods folder"
        )
        for row in self._mod_rows:
            self.mods_row.remove(row)
        self._mod_rows.clear()

        for mod in mods:
            title = GLib.markup_escape_text(mod["title"])
            row = Adw.ActionRow(title=title)
            image = Gtk.Image.new_from_icon_name(config.cfg.icons.mod)
            if mod["icon_bytes"]:
                with contextlib.suppress(GLib.Error):
                    image.set_from_pixbuf(pixbuf_from_bytes(mod["icon_bytes"]))
            row.add_prefix(image)

            switch = Gtk.Switch(active=mod["enabled"], valign=Gtk.Align.CENTER)
            switch.connect(
                "state-set",
                lambda _sw, _st, fn=mod["filename"]: (on_toggle(fn), False)[1],
            )
            delete_btn = Gtk.Button(
                icon_name=config.cfg.icons.remove,
                tooltip_text="Delete mod",
                valign=Gtk.Align.CENTER,
            )
            delete_btn.add_css_class("flat")
            delete_btn.connect(
                "clicked",
                lambda _b, fn=mod["filename"]: self.on_delete_mod(fn),
            )
            suffix = Gtk.Box(spacing=8, halign=Gtk.Align.END)
            suffix.append(delete_btn)
            suffix.append(switch)
            row.add_suffix(suffix)
            self.mods_row.add_row(row)
            self._mod_rows.append(row)


class ActionBar(Gtk.Box):
    """Floating island: status, progress, folder and one primary action."""

    def __init__(
        self, on_folder: Callable, on_install: Callable, on_play: Callable
    ):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.add_css_class("island")

        self.progress = Gtk.ProgressBar(visible=False)
        self.progress.add_css_class("osd")

        self.spinner = Adw.Spinner(
            visible=False,
            width_request=config.cfg.layout.spinner_size,
            height_request=config.cfg.layout.spinner_size,
        )
        self.status = Gtk.Label(
            label="Ready",
            xalign=0,
            hexpand=True,
            ellipsize=Pango.EllipsizeMode.END,
        )
        self.status.add_css_class("dim-label")

        self.folder = Gtk.Button(
            icon_name=config.cfg.icons.folder_open,
            tooltip_text="Open instance folder",
            valign=Gtk.Align.CENTER,
        )
        self.folder.add_css_class("circular")

        self.install = Gtk.Button(
            label="Install", icon_name=config.cfg.icons.download
        )
        self.install.add_css_class("pill")
        self.install.add_css_class("suggested-action")

        self.play = Gtk.Button(
            label="Play", icon_name=config.cfg.icons.play, visible=False
        )
        self.play.add_css_class("pill")
        self.play.add_css_class("suggested-action")

        self.folder.connect("clicked", lambda *_: on_folder())
        self.install.connect("clicked", lambda *_: on_install())
        self.play.connect("clicked", lambda *_: on_play())

        row = Gtk.Box(
            spacing=config.cfg.layout.bar_spacing, valign=Gtk.Align.CENTER
        )
        row.append(self.spinner)
        row.append(self.status)
        row.append(self.folder)
        row.append(self.install)
        row.append(self.play)

        self.append(self.progress)
        self.append(row)

    def set_ready(self, ready: bool) -> None:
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


class ModpackDialog(_ModrinthSearchBase):
    """Modrinth modpack search and install dialog."""

    def __init__(
        self,
        parent: Gtk.Widget,
        service: MinecraftService,
        on_created: Callable[[str], None],
    ):
        super().__init__(parent, "Browse Modpacks", service)
        self.on_created = on_created
        self._updating = False

        self.loader = config.cfg.loaders.list[1][0]
        self.version = "1.20.1"

        # Filters
        loaders = [
            loader[0]
            for loader in config.cfg.loaders.list
            if loader[0] != config.cfg.loaders.vanilla
        ]
        self.loader_row = Adw.ComboRow(title="Mod loader")
        self.loader_row.set_model(Gtk.StringList.new(loaders))
        self.loader_row.set_expression(
            Gtk.PropertyExpression.new(Gtk.StringObject, None, "string")
        )
        self.loader_row.connect("notify::selected", self._on_filter_changed)

        self.version_row = Adw.ComboRow(title="Minecraft version")
        self.version_row.set_model(Gtk.StringList.new([]))
        self.version_row.set_expression(
            Gtk.PropertyExpression.new(Gtk.StringObject, None, "string")
        )
        self.version_row.set_enable_search(True)
        self.version_row.set_sensitive(False)
        self.version_row.connect("notify::selected", self._on_filter_changed)

        filters = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL, spacing=12, homogeneous=True
        )
        lg = Adw.PreferencesGroup()
        lg.add(self.loader_row)
        vg = Adw.PreferencesGroup()
        vg.add(self.version_row)
        filters.append(lg)
        filters.append(vg)

        # Insert filters after search entry (index 1)
        self.box.insert_child_after(filters, self.search_entry)

        self.status_spinner = Adw.Spinner(
            visible=False,
            width_request=config.cfg.layout.spinner_size,
            height_request=config.cfg.layout.spinner_size,
        )
        self.status_label = Gtk.Label(
            label="", xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END
        )
        self.status_label.add_css_class("dim-label")
        self.cancel_btn = Gtk.Button(label="Cancel", visible=False)
        self.cancel_btn.add_css_class("flat")
        self.cancel_btn.add_css_class("destructive-action")
        self.cancel_btn.connect("clicked", self._on_cancel)
        self.progress = Gtk.ProgressBar(visible=False)
        self.progress.add_css_class("osd")
        self.progress_max = 1
        row = Gtk.Box(spacing=8)
        row.append(self.status_spinner)
        row.append(self.status_label)
        row.append(self.cancel_btn)
        status_box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=6,
            margin_top=6,
            margin_start=6,
            margin_end=6,
            margin_bottom=6,
        )
        status_box.append(row)
        status_box.append(self.progress)
        self.box.append(status_box)

        self._load_versions()
        self._do_search()

    def _on_filter_changed(self, *_args) -> None:
        """React to filter changes, ignoring programmatic version updates."""
        if self._updating:
            return
        loader_item = self.loader_row.get_selected_item()
        ver_item = self.version_row.get_selected_item()
        if loader_item:
            self.loader = loader_item.get_string()
        if ver_item:
            self.version = ver_item.get_string()
        self.offset = 0
        self._do_search()
        if loader_item:
            self._load_versions()

    def _load_versions(self) -> None:
        run_async(
            lambda: self.service.versions_for(self.loader),
            lambda v, _: self._versions_loaded(v or []),
        )

    def _versions_loaded(self, versions: list[str]) -> None:
        """Apply the version model without re-triggering the filter handler."""
        self._updating = True
        model = Gtk.StringList.new(versions)
        self.version_row.set_model(model)
        self.version_row.set_expression(
            Gtk.PropertyExpression.new(Gtk.StringObject, None, "string")
        )
        self.version_row.set_sensitive(bool(versions))
        if versions:
            if self.version in versions:
                self.version_row.set_selected(versions.index(self.version))
            else:
                self.version_row.set_selected(0)
                self.version = versions[0]
        self._updating = False

    def _fetch(self, offset: int):
        if not self.version:
            return None
        return self.modrinth.search_modpacks(
            self.query, self.loader, self.version, offset
        )

    def _add_hit_row(self, hit: dict) -> None:
        title = GLib.markup_escape_text(hit.get("title", ""))
        desc = GLib.markup_escape_text(hit.get("description", ""))
        row = Adw.ExpanderRow(title=title, subtitle=desc)

        img = Gtk.Image.new_from_icon_name(config.cfg.icons.mod)
        row.add_prefix(img)
        self._load_icon_async(hit.get("icon_url"), img)

        author = GLib.markup_escape_text(hit.get("author", "Unknown"))
        downloads = hit.get("downloads", 0)
        details = Adw.ActionRow(
            title=f"Author: {author}", subtitle=f"Downloads: {downloads:,}"
        )
        row.add_row(details)

        install_btn = Gtk.Button(
            icon_name=config.cfg.icons.download,
            tooltip_text="Create profile from modpack",
            valign=Gtk.Align.CENTER,
        )
        install_btn.add_css_class("flat")
        install_btn.add_css_class("suggested-action")
        install_btn.connect(
            "clicked",
            lambda _, pid=hit["project_id"], t=hit["title"]: self._install(
                pid, t, hit.get("icon_url")
            ),
        )
        row.add_suffix(install_btn)
        self.list_box.append(row)

    def _install(
        self, project_id: str, project_title: str, icon_url: str | None = None
    ) -> None:
        self._cancel = False
        self._created_profile = None
        self.status_spinner.set_visible(True)
        self.progress.set_visible(True)
        self.progress.set_fraction(0.0)
        self.progress_max = 1
        self.cancel_btn.set_visible(True)
        self.cancel_btn.set_sensitive(True)
        self.status_label.set_text(f"Installing {project_title}…")
        callback = {
            "setStatus": lambda text: self._report(
                self.status_label.set_text, text
            ),
            "setProgress": lambda value: self._report(
                self._set_progress, value
            ),
            "setMax": lambda maximum: self._report(
                self._set_progress_max, maximum
            ),
        }
        run_async(
            lambda: self._create_profile(
                project_id, project_title, icon_url, callback
            ),
            self._created,
        )

    def _on_cancel(self, _button) -> None:
        """Stop the install at the next progress event."""
        self._cancel = True
        self.cancel_btn.set_sensitive(False)
        self.status_label.set_text("Cancelling…")

    def _report(self, fn: Callable, *args) -> None:
        """Schedule a UI update, aborting the install when cancelled."""
        if self._cancel:
            raise InterruptedError("Cancelled")
        GLib.idle_add(fn, *args)

    def _set_progress(self, value: int) -> None:
        self.progress.set_fraction(value / self.progress_max)

    def _set_progress_max(self, maximum: int) -> None:
        self.progress_max = max(maximum, 1)

    def _create_profile(
        self,
        project_id: str,
        project_title: str,
        icon_url: str | None,
        callback: dict,
    ) -> tuple[str, str | None]:
        import minecraft_launcher_lib as mcl

        versions_data = self.modrinth.versions(
            project_id, self.loader, self.version
        )
        if not versions_data:
            raise ModrinthError(project_id)

        latest = versions_data[0]
        version_id = latest["id"]
        self.modrinth.get_version_data(version_id)

        safe_name = (
            "".join(c for c in project_title if c not in "/\\").strip()
            or project_id
        )
        directory = self.service.create_profile(safe_name)
        self._created_profile = safe_name
        mrpack_path = self.modrinth.download_modpack_version(
            project_id, version_id, directory
        )

        minecraft_version = None
        try:
            profile_dir = str(directory)
            mcl.mrpack.install_mrpack(
                mrpack_path, profile_dir, profile_dir, callback
            )

            index = self.modrinth.read_modpack_index(mrpack_path)
            deps = index.get("dependencies", {})
            minecraft_version = deps.get("minecraft")
            loader_map = {
                "fabric-loader": "fabric",
                "quilt-loader": "quilt",
                "forge": "forge",
                "neoforge": "neoforge",
            }
            detected_loader = next(
                (v for k, v in loader_map.items() if k in deps), "vanilla"
            )
            self.service.set_profile_loader(safe_name, detected_loader)

            if icon_url:
                with contextlib.suppress(Exception):
                    icon_data = self.modrinth.fetch(icon_url)
                    if icon_data:
                        self.service.set_profile_icon(safe_name, icon_data)
        finally:
            if mrpack_path.exists():
                mrpack_path.unlink()

        return safe_name, minecraft_version

    def _created(
        self, result: tuple[str, str | None] | None, error: Exception | None
    ) -> None:
        self.status_spinner.set_visible(False)
        self.progress.set_visible(False)
        self.cancel_btn.set_visible(False)
        if error:
            if self._cancel and self._created_profile:
                run_async(
                    lambda: self.service.delete_profile(self._created_profile),
                    lambda *_: None,
                )
            if self._cancel:
                self.status_label.set_text("Install cancelled")
                GLib.timeout_add(
                    config.cfg.layout.toast_timeout * 1000,
                    self._clear_cancel_status,
                )
            else:
                self.status_label.set_text(f"Error: {error}")
        elif result:
            profile_name, minecraft_version = result
            self.status_label.set_text("")
            self.on_created(profile_name, minecraft_version)
            self.close()

    def _clear_cancel_status(self) -> bool:
        """Hide the cancellation notice once it has had time to be read."""
        if self.status_label.get_text() == "Install cancelled":
            self.status_label.set_text("")
        return False
