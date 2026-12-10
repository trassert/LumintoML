"""Main window and application entry point."""

from __future__ import annotations

import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, GLib, Gtk

from modules.config import (
    APP_ID,
    APP_NAME,
    COLLAPSE_BREAKPOINT,
    CONTENT_MAX_WIDTH,
    ICON_FOLDER,
    ICON_SIDEBAR_HIDE,
    ICON_SIDEBAR_SHOW,
    SIDEBAR_MAX_WIDTH,
    SIDEBAR_MIN_WIDTH,
    TOAST_TIMEOUT,
    USERS_FILE,
    WINDOW_SIZE,
)
from modules.data import MinecraftService, UserManager
from modules.utils import ask_name, open_folder, run_async, wrap
from modules.widgets import AccountButton, ActionBar, InstancePage, ProfileSidebar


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
        content.set_bottom_bar_style(Adw.ToolbarStyle.RAISED)

        self.split = Adw.OverlaySplitView(
            sidebar=wrap(self.profiles),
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
            except Exception:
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
        root = MinecraftService.default_root()
        LauncherWindow(MinecraftService(root), UserManager(root / USERS_FILE), application=app).present()


if __name__ == "__main__":
    LauncherApp(application_id=APP_ID).run(sys.argv)
