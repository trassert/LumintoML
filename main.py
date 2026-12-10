"""Minecraft launcher — GTK4 / libadwaita frontend."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
from pathlib import Path
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Pango", "1.0")

import minecraft_launcher_lib as mcl
from gi.repository import Adw, Gio, GLib, Gtk, Pango

from modules.config import cfg

# --- Constants ---------------------------------------------------------------

APP_ID = "com.example.MinecraftLauncher"
APP_NAME = "Minecraft Launcher"
PROFILE_MARKER = ".pythongi"
USERS_FILE = "launcher_users.json"

WINDOW_SIZE = (820, 560)
SIDEBAR_MIN_WIDTH = 200
SIDEBAR_MAX_WIDTH = 260
COLLAPSE_BREAKPOINT = "max-width: 620sp"
CONTENT_MAX_WIDTH = 560
CONTENT_SPACING = 24
CONTENT_MARGIN = 24
BAR_SPACING = 12
TOAST_TIMEOUT = 3
AVATAR_HEADER = 22
AVATAR_ROW = 32
POPOVER_WIDTH = 260
SPINNER_SIZE = 16

VANILLA = "vanilla"
LOADERS: tuple[tuple[str, str], ...] = (
    (VANILLA, "Vanilla"),
    ("fabric", "Fabric"),
    ("forge", "Forge"),
    ("neoforge", "NeoForge"),
)
LOADER_NAMES = dict(LOADERS)

ICON_SIDEBAR_SHOW = "sidebar-show-symbolic"
ICON_SIDEBAR_HIDE = "sidebar-hide-symbolic"
ICON_FOLDER = "folder-symbolic"
ICON_FOLDER_OPEN = "folder-open-symbolic"
ICON_DOWNLOAD = "folder-download-symbolic"
ICON_PLAY = "media-playback-start-symbolic"
ICON_ADD = "list-add-symbolic"
ICON_REMOVE = "user-trash-symbolic"
ICON_CHECK = "object-select-symbolic"

OFFLINE_UUID = "00000000-0000-0000-0000-000000000000"
OFFLINE_TOKEN = "0"
DEFAULT_USERNAME = "Player"


def wrap(widget: Gtk.Widget) -> Gtk.Box:
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    box.append(widget)
    return box


def run_async(work: Callable, done: Callable | None = None) -> None:
    """Run work in a thread, then call done(result, error) on the main loop."""

    def target() -> None:
        try:
            result, error = work(), None
        except Exception as exc:  # noqa: BLE001 - surfaced in the UI
            result, error = None, exc
        if done is not None:
            GLib.idle_add(done, result, error)

    threading.Thread(target=target, daemon=True).start()


def open_folder(window: Gtk.Window, path: Path) -> None:
    """Open a directory in the system file manager."""
    path.mkdir(parents=True, exist_ok=True)
    Gtk.FileLauncher.new(Gio.File.new_for_path(str(path))).launch(window, None, None)


def ask_name(
    parent: Gtk.Widget,
    heading: str,
    body: str,
    action: str,
    validate: Callable[[str], bool],
    on_accept: Callable[[str], None],
) -> None:
    """Show a name prompt with a validated suggested response."""
    entry = Gtk.Entry(placeholder_text=heading, activates_default=True)
    dialog = Adw.AlertDialog(heading=heading, body=body)
    dialog.set_extra_child(entry)
    dialog.add_response("cancel", "Cancel")
    dialog.add_response("accept", action)
    dialog.set_response_appearance("accept", Adw.ResponseAppearance.SUGGESTED)
    dialog.set_default_response("accept")
    dialog.set_close_response("cancel")
    dialog.set_response_enabled("accept", False)
    entry.connect(
        "changed",
        lambda *_: dialog.set_response_enabled("accept", validate(entry.get_text().strip())),
    )

    def on_response(_dialog, response: str) -> None:
        if response == "accept":
            on_accept(entry.get_text().strip())

    dialog.connect("response", on_response)
    dialog.present(parent)


# --- Data --------------------------------------------------------------------


class UserManager:
    """Offline accounts, stored next to the instances."""

    def __init__(self, path: Path):
        self.path = path
        self.users: list[dict] = []
        self.active = ""
        self._load()

    def _load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.users = data.get("users") or []
            self.active = data.get("active", "")
        except (OSError, ValueError):
            pass
        if not self.users:
            self.users = [{"name": cfg.get("username") or DEFAULT_USERNAME}]
        if self.active not in self.names():
            self.active = self.users[0]["name"]

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                json.dumps({"active": self.active, "users": self.users}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass

    def names(self) -> list[str]:
        return [user["name"] for user in self.users]

    def current(self) -> dict:
        return next((u for u in self.users if u["name"] == self.active), self.users[0])

    def select(self, name: str) -> None:
        self.active = name
        self.save()

    def add(self, name: str) -> None:
        self.users.append({"name": name})
        self.active = name
        self.save()

    def remove(self, name: str) -> None:
        self.users = [u for u in self.users if u["name"] != name] or [{"name": DEFAULT_USERNAME}]
        if self.active not in self.names():
            self.active = self.users[0]["name"]
        self.save()


class MinecraftService:
    """Profiles, versions and mod loaders."""

    def __init__(self, root: Path):
        self.root = root
        self._releases: list[str] | None = None
        self._supported: dict[str, list[str]] = {}

    # Profiles

    def directory_for(self, profile: str) -> Path:
        return self.root / profile

    def profiles(self) -> list[str]:
        if not self.root.is_dir():
            return []
        return sorted(p.name for p in self.root.iterdir() if (p / PROFILE_MARKER).is_file())

    def create_profile(self, name: str) -> None:
        directory = self.directory_for(name)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / PROFILE_MARKER).touch()

    def installed(self, profile: str) -> set[str]:
        try:
            versions = mcl.utils.get_installed_versions(str(self.directory_for(profile)))
        except OSError:
            return set()
        return {version["id"] for version in versions}

    # Versions

    def releases(self) -> list[str]:
        if self._releases is None:
            releases = [v for v in mcl.utils.get_version_list() if v["type"] == "release"]
            releases.sort(key=lambda v: v["releaseTime"], reverse=True)
            self._releases = [v["id"] for v in releases]
        return self._releases

    def versions_for(self, loader: str) -> list[str]:
        """Minecraft versions the loader supports, newest first."""
        releases = self.releases()
        if loader == VANILLA:
            return releases
        if loader not in self._supported:
            supported = set(mcl.mod_loader.get_mod_loader(loader).get_minecraft_versions(True))
            self._supported[loader] = [v for v in releases if v in supported]
        return self._supported[loader]

    def resolve(self, loader: str, version: str) -> tuple[str, str | None]:
        """Return (install id, latest loader version) for the selection."""
        if loader == VANILLA:
            return version, None
        mod_loader = mcl.mod_loader.get_mod_loader(loader)
        loader_version = mod_loader.get_latest_loader_version(version)
        return mod_loader.get_installed_version(version, loader_version), loader_version

    def install(self, profile: str, version: str, loader: str, loader_version: str | None, callback: dict) -> str:
        directory = self.directory_for(profile)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / PROFILE_MARKER).touch()
        if loader == VANILLA:
            mcl.install.install_minecraft_version(version, str(directory), callback=callback)
            return version
        return mcl.mod_loader.get_mod_loader(loader).install(
            version, str(directory), loader_version=loader_version, callback=callback
        )

    def launch(self, profile: str, install_id: str, user: dict) -> None:
        options = {
            "username": user["name"],
            "uuid": user.get("uuid") or OFFLINE_UUID,
            "token": user.get("token") or OFFLINE_TOKEN,
        }
        directory = self.directory_for(profile)
        command = mcl.command.get_minecraft_command(install_id, str(directory), options)
        subprocess.run(command, check=False, cwd=directory)


# --- UI parts ----------------------------------------------------------------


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
        self.nick = Gtk.Label()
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
    """Bottom bar: progress, folder, install, play."""

    def __init__(self, on_folder: Callable, on_install: Callable, on_play: Callable):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.add_css_class("toolbar")
        self.progress = Gtk.ProgressBar(visible=False, margin_start=12, margin_end=12)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=BAR_SPACING)

        self.spinner = Adw.Spinner(visible=False, width_request=SPINNER_SIZE, height_request=SPINNER_SIZE)
        self.status = Gtk.Label(label="Ready", xalign=0, hexpand=True)
        self.status.set_ellipsize(Pango.EllipsizeMode.END)
        self.status.add_css_class("dim-label")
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


# --- Window ------------------------------------------------------------------


class LauncherWindow(Adw.ApplicationWindow):
    """Main window: sidebar + instance page + action bar."""

    def __init__(self, service: MinecraftService, users: UserManager, **kwargs):
        super().__init__(**kwargs)
        self.service = service
        self.busy = False
        self.progress_max = 1
        self.installed_ids: set[str] = set()
        self.preferred_version: str | None = None
        self._sidebar_pinned = True

        # ✅ Создаём сайдбар ДО использования wrap()
        self.profiles = ProfileSidebar(self.refresh_state, self.new_profile)

        self.set_default_size(*WINDOW_SIZE)
        self.set_title(APP_NAME)

        self.page = InstancePage(self.on_selection_changed)
        self.actions = ActionBar(self.open_instance_folder, self.install_clicked, self.play_clicked)
        self.accounts = AccountButton(users)

        self.title_widget = Adw.WindowTitle(title=APP_NAME)
        self.sidebar_toggle = Gtk.Button(icon_name=ICON_SIDEBAR_HIDE, tooltip_text="Toggle profiles")
        self.sidebar_toggle.add_css_class("flat")
        self.sidebar_toggle.connect("clicked", self.toggle_sidebar)

        header = Adw.HeaderBar(title_widget=self.title_widget)
        header.pack_start(self.sidebar_toggle)
        header.pack_end(self.accounts)

        empty = Adw.StatusPage(
            icon_name=ICON_FOLDER, title="No profile selected",
            description="Create a profile to install and launch Minecraft.",
        )
        empty_button = Gtk.Button(label="New Profile", halign=Gtk.Align.CENTER)
        empty_button.add_css_class("pill")
        empty_button.add_css_class("suggested-action")
        empty_button.connect("clicked", lambda *_: self.new_profile())
        empty.set_child(empty_button)

        scroll = Gtk.ScrolledWindow(child=Adw.Clamp(maximum_size=CONTENT_MAX_WIDTH, child=self.page), vexpand=True)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        self.stack = Gtk.Stack()
        self.stack.add_named(empty, "empty")
        self.stack.add_named(scroll, "main")

        content = Adw.ToolbarView()
        content.add_top_bar(header)
        content.set_content(self.stack)
        content.add_bottom_bar(self.actions)
        content.set_bottom_bar_style(Adw.ToolbarStyle.RAISED_BORDER)

        self.split = Adw.OverlaySplitView(
            sidebar=wrap(self.profiles),  # ✅ Теперь self.profiles уже существует
            content=content,
            min_sidebar_width=SIDEBAR_MIN_WIDTH,
            max_sidebar_width=SIDEBAR_MAX_WIDTH,
            pin_sidebar=True,
        )
        self.toasts = Adw.ToastOverlay(child=self.split)
        self.set_content(self.toasts)

        breakpoint = Adw.Breakpoint.new(Adw.BreakpointCondition.parse(COLLAPSE_BREAKPOINT))
        breakpoint.add_setter(self.split, "collapsed", True)
        breakpoint.connect("apply", lambda *_: self.split.set_show_sidebar(False))
        breakpoint.connect("unapply", lambda *_: self.split.set_show_sidebar(self._sidebar_pinned))
        self.add_breakpoint(breakpoint)
        self.split.connect("notify::show-sidebar", self._sync_toggle_icon)

        self.reload_profiles()
        self.load_versions()

    # State

    def toast(self, text: str) -> None:
        self.toasts.add_toast(Adw.Toast(title=text, timeout=TOAST_TIMEOUT))

    def _sync_toggle_icon(self, *_args) -> None:
        shown = self.split.get_show_sidebar()
        self.sidebar_toggle.set_icon_name(ICON_SIDEBAR_HIDE if shown else ICON_SIDEBAR_SHOW)

    def toggle_sidebar(self, _button) -> None:
        shown = not self.split.get_show_sidebar()
        self.split.set_show_sidebar(shown)
        if not self.split.get_collapsed():
            self._sidebar_pinned = shown

    def reload_profiles(self, select: str | None = None) -> None:
        self.profiles.reload(self.service.profiles(), select)
        self.refresh_state()

    def on_selection_changed(self) -> None:
        self.load_versions()

    def load_versions(self) -> None:
        loader = self.page.loader
        self.page.set_state(None, None, False, loading=True)
        self.refresh_state()
        run_async(
            lambda: self.service.versions_for(loader),
            lambda versions, error: self._versions_loaded(loader, versions, error),
        )

    def _versions_loaded(self, loader: str, versions: list[str] | None, error: Exception | None) -> None:
        if error:
            self.page.set_state(None, None, False, loading=False)
            self.toast(f"Could not load versions: {error}")
            return
        self.page.set_versions(loader, versions or [], self.preferred_version)
        self.refresh_state()

    def refresh_state(self) -> None:
        profile = self.profiles.selected()
        self.installed_ids = self.service.installed(profile) if profile else set()
        model = self.page.version_row.get_model()
        selected = self.page.version_row.get_selected()
        version = model.get_string(selected) if model and selected < model.get_n_items() else None

        install_id = None
        if version:
            try:
                install_id, _ = self.service.resolve(self.page.loader, version)
            except Exception:  # noqa: BLE001 - unsupported combination
                install_id = None
        ready = bool(install_id) and install_id in self.installed_ids

        self.title_widget.set_subtitle(profile or "")
        self.stack.set_visible_child_name("main" if profile else "empty")
        self.page.set_state(version, install_id, ready, loading=not self.page.version_row.get_sensitive())
        self.actions.folder.set_sensitive(bool(profile))
        self.actions.install.set_sensitive(bool(profile and install_id) and not self.busy)
        self.actions.play.set_sensitive(ready and not self.busy)
        self.page.switcher.set_sensitive(not self.busy)
        self.page.version_row.set_sensitive(bool(version) and not self.busy)

    def set_busy(self, busy: bool, with_progress: bool = False) -> None:
        self.busy = busy
        self.actions.set_busy(busy, with_progress)
        self.refresh_state()

    # Actions

    def new_profile(self) -> None:
        ask_name(
            self, "New profile", "Name of the directory that will hold this instance.", "Create",
            lambda name: bool(name) and name not in {".", ".."}
            and not any(c in name for c in "/\\") and name not in self.service.profiles(),
            self._create_profile,
        )

    def _create_profile(self, name: str) -> None:
        self.service.create_profile(name)
        self.reload_profiles(name)
        self.toast(f"Profile “{name}” created")

    def open_instance_folder(self) -> None:
        profile = self.profiles.selected()
        if profile:
            open_folder(self, self.service.directory_for(profile))

    def install_clicked(self) -> None:
        profile, version, loader = self.profiles.selected(), self.page.version, self.page.loader
        if not profile or not version:
            return
        self.actions.set_status(f"Installing {version}…")
        self.set_busy(True, with_progress=True)
        callback = {
            "setStatus": lambda text: GLib.idle_add(self.actions.set_status, text),
            "setProgress": lambda value: GLib.idle_add(self.actions.set_progress, value, self.progress_max),
            "setMax": self._set_progress_max,
        }
        run_async(
            lambda: self.service.install(profile, version, loader, self.service.resolve(loader, version)[1], callback),
            self._install_done,
        )

    def _set_progress_max(self, maximum: int) -> None:
        GLib.idle_add(setattr, self, "progress_max", max(maximum, 1))

    def _install_done(self, install_id: str | None, error: Exception | None) -> None:
        self.set_busy(False)
        if error:
            self.actions.set_status(f"Error: {error}")
            self.toast(f"Installation failed: {error}")
            return
        self.preferred_version = self.page.version
        self.actions.set_status(f"{install_id} installed")
        self.toast(f"{install_id} installed")

    def play_clicked(self) -> None:
        profile, install_id = self.profiles.selected(), self.page.install_id
        if not profile or not install_id:
            return
        user = self.accounts.users.current()
        self.actions.set_status(f"Running {install_id}…")
        self.set_busy(True)
        run_async(lambda: self.service.launch(profile, install_id, user), self._play_done)

    def _play_done(self, _result, error: Exception | None) -> None:
        self.set_busy(False)
        if error:
            self.actions.set_status(f"Error: {error}")
            self.toast(f"Launch failed: {error}")
        else:
            self.actions.set_status("Minecraft closed")


class LauncherApp(Adw.Application):
    """Application entry point."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.connect("activate", self.on_activate)

    def on_activate(self, app: Adw.Application) -> None:
        root = Path(cfg.get("minecraft_directory") or mcl.utils.get_minecraft_directory())
        LauncherWindow(MinecraftService(root), UserManager(root / USERS_FILE), application=app).present()


if __name__ == "__main__":
    LauncherApp(application_id=APP_ID).run(sys.argv)