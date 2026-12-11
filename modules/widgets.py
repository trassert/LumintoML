"""Sidebar, account button, instance page and bottom action bar."""

from __future__ import annotations

import contextlib

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Pango", "1.0")

from typing import TYPE_CHECKING  # noqa: E402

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

        new_button = Gtk.Button(
            icon_name=config.cfg.icons.add, tooltip_text="New profile"
        )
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
            icon_path = self.service.get_profile_icon(name)
            if icon_path:
                img = self._create_icon_image(icon_path)
            else:
                img = Gtk.Image.new_from_icon_name(config.cfg.icons.folder)
            row.add_prefix(img)
            row.add_suffix(self._actions_menu(name))

            # Add margin between icon and title, keep menu button at right edge
            main_box = row.get_first_child()
            if main_box:
                prefix_box = main_box.get_first_child()
                if prefix_box:
                    img = prefix_box.get_first_child()
                    if img:
                        img.set_margin_end(8)
                labels_box = (
                    prefix_box.get_next_sibling().get_next_sibling()
                    if prefix_box
                    else None
                )
                if labels_box:
                    labels_box.set_margin_start(4)

            # Prevent title label from wrapping and making row too tall
            def fix_title_label(w: Gtk.Widget, target: str) -> bool:
                if isinstance(w, Gtk.Label) and w.get_text() == target:
                    w.set_wrap(False)
                    w.set_ellipsize(Pango.EllipsizeMode.END)
                    return True
                child = w.get_first_child()
                while child:
                    if fix_title_label(child, target):
                        return True
                    child = child.get_next_sibling()
                return False

            fix_title_label(row, name)
            self.list.append(row)
            if name == previous:
                self.list.select_row(row)

    def _create_icon_image(self, icon_path: Path) -> Gtk.Image:
        """Create a 32px icon image from file (supports WebP, PNG, etc.)."""
        import gi

        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import Gdk, GdkPixbuf

        pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(
            str(icon_path),
            config.cfg.layout.icon_size,
            config.cfg.layout.icon_size,
            False,
        )
        tex = Gdk.Texture.new_for_pixbuf(pix)
        img = Gtk.Image.new_from_paintable(tex)
        img.set_pixel_size(config.cfg.layout.icon_size)
        return img

    def _actions_menu(self, name: str) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        popover = Gtk.Popover(child=box)
        for label, callback in (
            ("Rename", self.on_rename),
            ("Delete", self.on_delete),
        ):
            button = Gtk.Button(label=label)
            button.add_css_class("flat")
            button.connect(
                "clicked",
                lambda *_b, c=callback, p=popover: (c(name), p.popdown()),
            )
            box.append(button)
        button = Gtk.MenuButton(
            icon_name=config.cfg.icons.menu,
            tooltip_text="Profile actions",
            valign=Gtk.Align.CENTER,
        )
        button.add_css_class("flat")
        button.set_popover(popover)
        return button


class AccountButton(Gtk.MenuButton):
    """Header button with the account list."""

    def __init__(self, users: UserManager):
        super().__init__(tooltip_text="Account")
        self.users = users
        self.add_css_class("flat")
        self.avatar = Adw.Avatar(
            size=config.cfg.layout.avatar_header, show_initials=True
        )
        child = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        child.append(self.avatar)
        self.nick = Gtk.Label(
            max_width_chars=config.cfg.layout.nick_max_width,
            ellipsize=Pango.EllipsizeMode.END,
        )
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
        add_button = Gtk.Button(
            label="Add account", icon_name=config.cfg.icons.add
        )
        add_button.add_css_class("flat")
        add_button.connect("clicked", self._on_add)
        box.append(listing)
        box.append(add_button)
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
            remove = Gtk.Button(
                icon_name=config.cfg.icons.remove,
                tooltip_text="Remove",
                valign=Gtk.Align.CENTER,
            )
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
            self,
            "Add account",
            "Offline nickname used to launch the game.",
            "Add",
            lambda name: bool(name) and name not in self.users.names(),
            self._accept_new,
        )

    def _accept_new(self, name: str) -> None:
        self.users.add(name)
        self.refresh()


class ModrinthDialog(Adw.Window):
    """Modrinth mod search and install dialog with pagination and debounced search."""

    def __init__(
        self,
        parent: Gtk.Widget,
        profile: str,
        loader: str,
        version: str,
        service: MinecraftService,
        on_installed: Callable[[], None],
    ) -> None:
        super().__init__(
            transient_for=parent,
            title="Browse Mods",
            modal=True,
            default_width=520,
            default_height=640,
        )
        self.profile = profile
        self.loader = loader
        self.version = version
        self.service = service
        self.on_installed = on_installed
        self.modrinth = service.modrinth
        self.offset = 0
        self.query = ""
        self.total_hits = 0
        self._search_timer_id: int | None = None
        self._request = 0

        box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            margin_top=12,
            margin_bottom=12,
            margin_start=12,
            margin_end=12,
        )
        header = Adw.HeaderBar(
            title_widget=Adw.WindowTitle(
                title="Browse Mods", subtitle=f"{loader.capitalize()} {version}"
            )
        )
        self.search_entry = Gtk.SearchEntry(placeholder_text="Search Modrinth…")
        self.search_entry.connect("search-changed", self._on_search)

        self.list_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.list_box.add_css_class("boxed-list")
        scroll = Gtk.ScrolledWindow(child=self.list_box, vexpand=True)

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
            halign=Gtk.Align.CENTER,
            margin_top=6,
        )
        paginator.append(self.prev_btn)
        paginator.append(self.next_btn)

        box.append(self.search_entry)
        box.append(scroll)
        box.append(paginator)

        content = Adw.ToolbarView()
        content.add_top_bar(header)
        content.set_content(box)
        self.set_content(content)
        self._search("")

    def _on_search(self, entry: Gtk.SearchEntry) -> None:
        self.query = entry.get_text()
        self.offset = 0
        if self._search_timer_id is not None:
            GLib.source_remove(self._search_timer_id)
        self._search_timer_id = GLib.timeout_add(300, self._trigger_search)

    def _trigger_search(self) -> bool:
        self._search_timer_id = None
        self._search(self.query)
        return False

    def _change_page(self, delta: int) -> None:
        self.offset = max(0, self.offset + delta)
        self._search(self.query)

    def _search(self, query: str) -> None:
        self._request += 1
        request = self._request
        run_async(
            lambda offset=self.offset: self.modrinth.search(
                query, self.loader, self.version, offset
            ),
            lambda data, _error: (
                self._populate(data)
                if data and request == self._request
                else None
            ),
        )

    def _populate(self, data: dict) -> None:
        hits = data.get("hits", [])
        self.total_hits = data.get("total_hits", 0)
        self.prev_btn.set_sensitive(self.offset > 0)
        self.next_btn.set_sensitive(
            self.offset + config.cfg.modrinth.search_limit < self.total_hits
        )

        self.list_box.remove_all()

        for hit in hits:
            title = GLib.markup_escape_text(hit.get("title", ""))
            desc = GLib.markup_escape_text(hit.get("description", ""))
            row = Adw.ExpanderRow(title=title, subtitle=desc)
            img = Gtk.Image.new_from_icon_name(config.cfg.icons.mod)
            row.add_prefix(img)
            if hit.get("icon_url"):
                run_async(
                    lambda url=hit["icon_url"]: pixbuf_from_bytes(
                        self.modrinth.fetch(url)
                    ),
                    lambda pixbuf, _error, image=img: (
                        image.set_from_pixbuf(pixbuf) if pixbuf else None
                    ),
                )

            author = GLib.markup_escape_text(hit.get("author", "Unknown"))
            downloads = hit.get("downloads", 0)
            details_row = Adw.ActionRow(
                title=f"Author: {author}", subtitle=f"Downloads: {downloads:,}"
            )
            row.add_row(details_row)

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
            self._installed,
        )

    def _installed(self, _result, error: Exception | None) -> None:
        if not error:
            self.on_installed()
            self.close()


class InstancePage(Gtk.Box):
    """Loader, version and installed state of one instance."""

    def __init__(
        self,
        on_version_changed: Callable,
        on_loader_changed: Callable,
        on_add_mod: Callable,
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
        self._current_mods_sig: tuple = ()

        self.switcher = Adw.ToggleGroup(
            homogeneous=True, can_shrink=True, halign=Gtk.Align.CENTER
        )
        self.switcher.add_css_class("round")
        for loader_id, title in config.cfg.loaders.list:
            toggle = Adw.Toggle()
            toggle.set_name(loader_id)
            toggle.set_label(title)
            self.switcher.add(toggle)
        self.switcher.set_active_name(config.cfg.loaders.vanilla)
        self.switcher.connect(
            "notify::active-name",
            lambda *_: self._on_loader_changed(on_loader_changed),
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

        self.mods_row = Adw.ExpanderRow(title="Mods")
        self.mods_row.set_icon_name(config.cfg.icons.mod)
        self.mods_row.set_visible(False)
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
        """Set the active loader programmatically."""
        self.switcher.set_active_name(loader)

    def _on_loader_changed(self, on_loader_changed: Callable) -> None:
        self.loader = (
            self.switcher.get_active_name() or config.cfg.loaders.vanilla
        )
        on_loader_changed()

    def set_versions(
        self, loader: str, versions: list[str], preferred: str | None
    ) -> None:
        if loader != self.loader:
            return
        self.version_row.set_model(Gtk.StringList.new(versions))
        self.version_row.set_sensitive(bool(versions))
        if versions:
            self.version_row.set_selected(
                versions.index(preferred) if preferred in versions else 0
            )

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
        """Update installed mods list efficiently with local icons."""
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
                lambda _sw, _state, fn=mod["filename"]: (on_toggle(fn), False)[
                    1
                ],
            )
            row.add_suffix(switch)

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
            spacing=config.cfg.layout.bar_spacing,
            valign=Gtk.Align.CENTER,
        )
        row.append(self.spinner)
        row.append(self.status)
        row.append(self.folder)
        row.append(self.install)
        row.append(self.play)
        self.append(self.progress)
        self.append(row)

    def set_ready(self, ready: bool) -> None:
        """Show Play if version is installed, else Install."""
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


class ModpackDialog(Adw.Window):
    """Modrinth modpack search and install dialog with pagination and debounced search."""

    def __init__(
        self,
        parent: Gtk.Widget,
        service: MinecraftService,
        on_created: Callable[[str], None],
    ) -> None:
        super().__init__(
            transient_for=parent,
            title="Browse Modpacks",
            modal=True,
            default_width=520,
            default_height=640,
        )
        self.service = service
        self.on_created = on_created
        self.modrinth = service.modrinth
        self.offset = 0
        self.query = ""
        self.total_hits = 0
        self._search_timer_id: int | None = None
        self._request = 0
        self.loader = config.cfg.loaders.list[1][0]
        self.version = "1.20.1"

        box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=12,  # ← отступы между блоками
            margin_top=12,
            margin_bottom=12,
            margin_start=12,
            margin_end=12,
        )
        header = Adw.HeaderBar(
            title_widget=Adw.WindowTitle(title="Browse Modpacks")
        )
        self.search_entry = Gtk.SearchEntry(
            placeholder_text="Search Modrinth modpacks…"
        )
        self.search_entry.connect("search-changed", self._on_search)

        self.loader_row = Adw.ComboRow(title="Mod loader")
        loaders = [
            ldr[0]
            for ldr in config.cfg.loaders.list
            if ldr[0] != config.cfg.loaders.vanilla
        ]
        self.loader_row.set_model(Gtk.StringList.new(loaders))
        self.loader_row.set_expression(
            Gtk.PropertyExpression.new(Gtk.StringObject, None, "string")
        )
        self.loader_row.set_selected(0)
        self.loader_row.connect("notify::selected", self._on_loader_changed)

        self.version_row = Adw.ComboRow(title="Minecraft version")
        self.version_row.set_model(Gtk.StringList.new([]))
        self.version_row.set_expression(
            Gtk.PropertyExpression.new(Gtk.StringObject, None, "string")
        )
        self.version_row.set_enable_search(True)
        self.version_row.set_sensitive(False)
        self.version_row.connect("notify::selected", self._on_version_changed)

        self.list_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.list_box.add_css_class("boxed-list")
        scroll = Gtk.ScrolledWindow(child=self.list_box, vexpand=True)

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
            halign=Gtk.Align.CENTER,
            margin_top=6,
        )
        paginator.append(self.prev_btn)
        paginator.append(self.next_btn)

        # ── loader и version в одну строку ────────────────────────────
        loader_group = Adw.PreferencesGroup()
        loader_group.add(self.loader_row)
        loader_group.set_hexpand(True)

        version_group = Adw.PreferencesGroup()
        version_group.add(self.version_row)
        version_group.set_hexpand(True)

        filters = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL,
            spacing=12,
            homogeneous=True,  # обе колонки одинаковой ширины
        )
        filters.append(loader_group)
        filters.append(version_group)
        # ──────────────────────────────────────────────────────────────

        box.append(self.search_entry)
        box.append(filters)
        box.append(scroll)
        box.append(paginator)

        self.status_spinner = Adw.Spinner(
            visible=False, width_request=20, height_request=20
        )
        self.status_label = Gtk.Label(
            label="", xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END
        )
        self.status_label.add_css_class("dim-label")
        status_box = Gtk.Box(
            spacing=8,
            margin_top=6,
            margin_start=6,
            margin_end=6,
            margin_bottom=6,
        )
        status_box.append(self.status_spinner)
        status_box.append(self.status_label)
        box.append(status_box)

        content = Adw.ToolbarView()
        content.add_top_bar(header)
        content.set_content(box)
        self.set_content(content)

        self._load_versions()
        self._search("")

    def _on_loader_changed(self, _row, _pspec) -> None:
        self.loader = self.loader_row.get_selected_item().get_string()
        self._load_versions()
        self.offset = 0
        self._search(self.query)

    def _on_version_changed(self, _row, _pspec) -> None:
        """Re-run search when the selected Minecraft version changes."""
        self.version = self.version_row.get_selected_item().get_string()
        self.offset = 0
        self._search(self.query)

    def _load_versions(self) -> None:
        run_async(
            lambda: self.service.versions_for(self.loader),
            lambda versions, _error: self._versions_loaded(versions or []),
        )

    def _versions_loaded(self, versions: list[str]) -> None:
        self.version_row.set_model(Gtk.StringList.new(versions))
        self.version_row.set_sensitive(bool(versions))
        if versions:
            self.version_row.set_selected(0)
            self.version = versions[0]

    def _on_search(self, entry: Gtk.SearchEntry) -> None:
        self.query = entry.get_text()
        self.offset = 0
        if self._search_timer_id is not None:
            GLib.source_remove(self._search_timer_id)
        self._search_timer_id = GLib.timeout_add(300, self._trigger_search)

    def _trigger_search(self) -> bool:
        self._search_timer_id = None
        self._search(self.query)
        return False

    def _change_page(self, delta: int) -> None:
        self.offset = max(0, self.offset + delta)
        self._search(self.query)

    def _search(self, query: str) -> None:
        self._request += 1
        request = self._request
        version = self.version_row.get_selected_item()
        if not version:
            return
        self.version = version.get_string()
        run_async(
            lambda offset=self.offset: self.modrinth.search_modpacks(
                query, self.loader, self.version, offset
            ),
            lambda data, _error: (
                self._populate(data)
                if data and request == self._request
                else None
            ),
        )

    def _populate(self, data: dict) -> None:
        hits = data.get("hits", [])
        self.total_hits = data.get("total_hits", 0)
        self.prev_btn.set_sensitive(self.offset > 0)
        self.next_btn.set_sensitive(
            self.offset + config.cfg.modrinth.search_limit < self.total_hits
        )

        self.list_box.remove_all()

        for hit in hits:
            title = GLib.markup_escape_text(hit.get("title", ""))
            desc = GLib.markup_escape_text(hit.get("description", ""))
            row = Adw.ExpanderRow(title=title, subtitle=desc)
            img = Gtk.Image.new_from_icon_name(config.cfg.icons.mod)
            row.add_prefix(img)
            if hit.get("icon_url"):
                run_async(
                    lambda url=hit["icon_url"]: pixbuf_from_bytes(
                        self.modrinth.fetch(url)
                    ),
                    lambda pixbuf, _error, image=img: (
                        image.set_from_pixbuf(pixbuf) if pixbuf else None
                    ),
                )

            author = GLib.markup_escape_text(hit.get("author", "Unknown"))
            downloads = hit.get("downloads", 0)
            details_row = Adw.ActionRow(
                title=f"Author: {author}", subtitle=f"Downloads: {downloads:,}"
            )
            row.add_row(details_row)

            install_btn = Gtk.Button(
                icon_name=config.cfg.icons.download,
                tooltip_text="Create profile from modpack",
                valign=Gtk.Align.CENTER,
            )
            install_btn.add_css_class("flat")
            install_btn.add_css_class("suggested-action")
            icon_url = hit.get("icon_url")
            install_btn.connect(
                "clicked",
                lambda _, pid=hit["project_id"], title=hit["title"], iurl=icon_url: (
                    self._install(pid, title, iurl)
                ),
            )
            row.add_suffix(install_btn)

            self.list_box.append(row)

    def _install(
        self, project_id: str, project_title: str, icon_url: str | None = None
    ) -> None:
        self.status_spinner.set_visible(True)
        self.status_label.set_text(f"Installing {project_title}…")
        run_async(
            lambda: self._create_profile_from_modpack(
                project_id, project_title, icon_url
            ),
            self._created,
        )

    def _create_profile_from_modpack(
        self, project_id: str, project_title: str, icon_url: str | None = None
    ) -> str:
        """Create profile from modpack: download and install mrpack version."""
        import minecraft_launcher_lib as mcl
        from gi.repository import GLib

        def set_status(text: str) -> None:
            GLib.idle_add(self.status_label.set_text, text)

        def set_progress(value: int) -> None:
            pass

        def set_max(max_val: int) -> None:
            pass

        callback = {
            "setStatus": set_status,
            "setProgress": set_progress,
            "setMax": set_max,
        }

        versions_data = self.modrinth.versions(
            project_id, self.loader, self.version
        )
        if not versions_data:
            raise ModrinthError(project_id)

        latest = versions_data[0]
        version_id = latest["id"]

        self.modrinth.get_version_data(version_id)

        profile_name = project_title
        profile_name = "".join(
            c for c in profile_name if c not in "/\\"
        ).strip()
        if not profile_name:
            profile_name = project_id

        directory = self.service.create_profile(profile_name)

        mrpack_path = self.modrinth.download_modpack_version(
            project_id, version_id, directory
        )

        try:
            profile_dir = str(directory)
            mcl.mrpack.install_mrpack(
                mrpack_path, profile_dir, profile_dir, callback
            )
            index = self.modrinth.read_modpack_index(mrpack_path)
            deps = index.get("dependencies", {})
            loader = "vanilla"
            for key in ("fabric-loader", "quilt-loader", "forge", "neoforge"):
                if key in deps:
                    loader = {
                        "fabric-loader": "fabric",
                        "quilt-loader": "quilt",
                        "forge": "forge",
                        "neoforge": "neoforge",
                    }[key]
                    break
            self.service.set_profile_loader(profile_name, loader)
            if icon_url:
                try:
                    icon_data = self.modrinth.fetch(icon_url)
                    if icon_data:
                        self.service.set_profile_icon(profile_name, icon_data)
                except Exception:
                    pass
        finally:
            if mrpack_path.exists():
                mrpack_path.unlink()

        return profile_name

    def _created(
        self, profile_name: str | None, error: Exception | None
    ) -> None:
        self.status_spinner.set_visible(False)
        self.status_label.set_text("")
        if error:
            self.status_label.set_text(f"Error: {error}")
            return
        if profile_name:
            self.on_created(profile_name)
            self.close()
