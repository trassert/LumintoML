"""Main window and application entry point."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import (  # noqa: E402
    Adw,
    Gdk,
    Gio,
    GLib,
    Gtk,
)

from modules import config, i18n  # noqa: E402
from modules.account_button import AccountButton  # noqa: E402
from modules.action_bar import ActionBar  # noqa: E402
from modules.data import MinecraftService, UserManager  # noqa: E402
from modules.instance_page import InstancePage  # noqa: E402
from modules.language_menu import LanguageMenu  # noqa: E402
from modules.modpack_dialog import ModpackDialog  # noqa: E402
from modules.modrinth_dialog import ModrinthDialog, ResourcePackDialog  # noqa: E402
from modules.settings import Settings  # noqa: E402
from modules.sidebar import ProfileSidebar  # noqa: E402
from modules.utils import ask_name, open_folder, run_async, wrap  # noqa: E402

CSS = """
.island {
    background: @card_bg_color;
    color: @card_fg_color;
    border-radius: 22px;
    padding: 10px 12px;
    box-shadow: 0 4px 16px alpha(black, 0.22), 0 0 0 1px alpha(@card_fg_color, 0.08);
}

.search-scroll,
.content-scroll {
    color: @card_fg_color;
    border-bottom-left-radius: 12px;
    border-bottom-right-radius: 12px;
}

.content-scroll {
    border-bottom-left-radius: 22px;
    border-bottom-right-radius: 22px;
}

navigation-sidebar {
    border-radius: 0;
}

menu-button.flat:checked,
menu-button.flat:hover {
    border-radius: 4px;
    background: alpha(@card_fg_color, 0.1);
}

listview row menuitem,
.navigation-sidebar row GtkMenuButton {
    min-height: 0;
    min-width: 0;
    padding: 4px;
}

.navigation-sidebar row {
    padding-left: 2px;
    padding-right: 2px;
}
"""


def load_css() -> None:
    provider = Gtk.CssProvider()
    provider.load_from_string(CSS)
    Gtk.StyleContext.add_provider_for_display(
        Gdk.Display.get_default(),
        provider,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
    )


class LauncherWindow(Adw.ApplicationWindow):
    """Main window: sidebar + instance page + action bar."""

    def __init__(
        self,
        service: MinecraftService,
        users: UserManager,
        settings: Settings,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.service = service
        self.settings = settings
        self.busy = False
        self.progress_max = 1
        self.installed_ids: set[str] = set()
        self.preferred_version: str | None = None
        self._sidebar_pinned = True

        self.profiles = ProfileSidebar(
            self.service,
            self.on_profile_changed,
            self.new_profile,
            self.delete_profile,
            self.rename_profile,
        )

        self.set_default_size(*config.cfg.window.size)
        self.set_title(config.cfg.app.name)

        self.connect("close-request", lambda *_: self.get_application().quit())

        self.page = InstancePage(
            self.on_version_changed,
            self.on_loader_changed_ui,
            self.open_modrinth_dialog,
            self.delete_mod,
            self.open_resourcepack_dialog,
            self.delete_resourcepack,
        )
        self.actions = ActionBar(
            self.open_instance_folder, self.install_clicked, self.play_clicked
        )
        self.accounts = AccountButton(users)
        self.settings_button = Gtk.MenuButton(
            icon_name="emblem-system-symbolic", tooltip_text="Settings"
        )
        self.settings_button.add_css_class("flat")
        self.settings_menu = Gio.Menu()
        self.settings_menu.append("Language", "app.language")
        self.settings_button.set_menu_model(self.settings_menu)

        self.title_widget = Adw.WindowTitle(
            title=config.cfg.app.name, subtitle=""
        )
        self.sidebar_toggle = Gtk.Button(
            icon_name=config.cfg.icons.sidebar_hide,
            tooltip_text=i18n.cfg.toggle_profiles,
        )
        self.sidebar_toggle.add_css_class("flat")
        self.sidebar_toggle.connect("clicked", self.toggle_sidebar)
        self.language = LanguageMenu(on_change=self.refresh_strings)
        self.settings_button = Gtk.MenuButton(
            icon_name="emblem-system-symbolic", tooltip_text="Settings"
        )
        self.settings_button.add_css_class("flat")
        self.settings_menu = Gio.Menu()
        self.settings_menu.append("Language", "app.language")
        self.settings_button.set_menu_model(self.settings_menu)

        self.add_action(Gio.SimpleAction.new("language", None))
        self.lookup_action("language").connect(
            "activate", self._open_language_dialog
        )

        header = Adw.HeaderBar(title_widget=self.title_widget)
        header.pack_start(self.sidebar_toggle)
        header.pack_end(self.language)
        header.pack_end(self.settings_button)
        header.pack_end(self.accounts)

        self.empty = Adw.StatusPage(
            icon_name=config.cfg.icons.folder,
            title=i18n.cfg.no_profile_selected,
            description=i18n.cfg.new_profile_desc,
        )
        self.empty_button = Gtk.Button(
            label=i18n.cfg.new_profile, halign=Gtk.Align.CENTER
        )
        self.empty_button.add_css_class("pill")
        self.empty_button.add_css_class("suggested-action")
        self.empty_button.connect("clicked", lambda *_: self.new_profile())
        self.empty.set_child(self.empty_button)

        scroll = Gtk.ScrolledWindow(
            child=Adw.Clamp(
                maximum_size=config.cfg.layout.content_max_width,
                child=self.page,
            ),
            vexpand=True,
        )
        scroll.add_css_class("content-scroll")
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        self.stack = Gtk.Stack()
        self.stack.add_named(self.empty, "empty")
        self.stack.add_named(scroll, "main")

        island = Adw.Clamp(
            maximum_size=config.cfg.window.island_max_width,
            child=self.actions,
            margin_start=12,
            margin_end=12,
            margin_top=6,
            margin_bottom=12,
        )
        content = Adw.ToolbarView()
        content.add_top_bar(header)
        content.set_content(self.stack)
        content.add_bottom_bar(island)
        content.set_bottom_bar_style(Adw.ToolbarStyle.FLAT)

        self.split = Adw.OverlaySplitView(
            sidebar=wrap(self.profiles),
            content=content,
            min_sidebar_width=config.cfg.window.sidebar_min_width,
            max_sidebar_width=config.cfg.window.sidebar_max_width,
            pin_sidebar=True,
        )
        self.toasts = Adw.ToastOverlay(child=self.split)
        self.set_content(self.toasts)

        breakpoint = Adw.Breakpoint.new(
            Adw.BreakpointCondition.parse(config.cfg.window.collapse_breakpoint)
        )
        breakpoint.add_setter(self.split, "collapsed", True)
        breakpoint.connect(
            "apply", lambda *_: self.split.set_show_sidebar(False)
        )
        breakpoint.connect(
            "unapply",
            lambda *_: self.split.set_show_sidebar(self._sidebar_pinned),
        )
        self.add_breakpoint(breakpoint)
        self.split.connect("notify::show-sidebar", self._sync_toggle_icon)

        self.reload_profiles()
        self.load_versions()

    def toast(self, text: str) -> None:
        self.toasts.add_toast(
            Adw.Toast(title=text, timeout=config.cfg.layout.toast_timeout)
        )

    def _sync_toggle_icon(self, *_args) -> None:
        shown = self.split.get_show_sidebar()
        self.sidebar_toggle.set_icon_name(
            config.cfg.icons.sidebar_hide
            if shown
            else config.cfg.icons.sidebar_show
        )

    def _open_language_dialog(self, *_) -> None:
        dialog = Adw.Window(title="Language")
        list_box = Gtk.ListBox()
        list_box.add_css_class("boxed-list")

        for code, title in config.cfg.i18n.locales:
            row = Adw.ActionRow(title=title)
            if code == self.settings.get(
                "locale", config.cfg.i18n.default_locale
            ):
                check = Gtk.Image.new_from_icon_name("object-select-symbolic")
                row.add_suffix(check)
            row.connect("activated", self._change_language, code, dialog)
            list_box.append(row)

        dialog.set_content(list_box)
        dialog.set_modal(True)
        dialog.set_transient_for(self)
        dialog.present()

    def _change_language(self, row, code, dialog) -> None:
        i18n.get().set_locale(code)
        dialog.destroy()
        self.refresh_strings()

    def _on_settings_toggled(self, *_args) -> None:
        shown = self.split.get_show_sidebar()
        self.sidebar_toggle.set_icon_name(
            config.cfg.icons.sidebar_hide
            if shown
            else config.cfg.icons.sidebar_show
        )

    def toggle_sidebar(self, _button) -> None:
        shown = not self.split.get_show_sidebar()
        self.split.set_show_sidebar(shown)
        if not self.split.get_collapsed():
            self._sidebar_pinned = shown

    def refresh_strings(self) -> None:
        """Re-apply translated text to persistent widgets after a locale change."""
        self.sidebar_toggle.set_tooltip_text(i18n.cfg.toggle_profiles)
        self.empty.set_title(i18n.cfg.no_profile_selected)
        self.empty.set_description(i18n.cfg.new_profile_desc)
        self.empty_button.set_label(i18n.cfg.new_profile)
        self.page.apply_labels()
        self.actions.apply_labels()
        self.profiles.apply_labels()
        self.accounts.apply_labels()
        self.language.refresh()
        self.refresh_state()

    def reload_profiles(self, select: str | None = None) -> None:
        self.profiles.reload(self.service.profiles(), select)
        self.refresh_state()

    def on_profile_changed(self) -> None:
        """Restore the saved loader of the selected profile."""
        profile = self.profiles.selected()
        loader = self.service.get_profile_loader(profile)
        if profile and loader != self.page.loader:
            self.page.set_loader(loader)
        else:
            self.refresh_state()

    def on_version_changed(self) -> None:
        self.refresh_state()

    def on_loader_changed_ui(self) -> None:
        profile = self.profiles.selected()
        loader = self.page.loader
        if profile:
            self.service.set_profile_loader(profile, loader)
        self.load_versions()

    def load_versions(self) -> None:
        loader = self.page.loader
        self.page.set_state(None, None, False, loading=True)
        self.refresh_state()
        run_async(
            lambda: self.service.versions_for(loader),
            lambda versions, error: self._versions_loaded(
                loader, versions, error
            ),
        )

    def _versions_loaded(
        self, loader: str, versions: list[str] | None, error: Exception | None
    ) -> None:
        if error:
            self.page.set_state(None, None, False, loading=False)
            self.toast(i18n.t("could_not_load_versions", error=error))
            return
        self.page.set_versions(
            loader, versions or [], self.preferred_version, self.installed_ids
        )
        self.refresh_state()

    def refresh_state(self) -> None:
        profile = self.profiles.selected()
        self.installed_ids = (
            self.service.installed(profile) if profile else set()
        )
        model = self.page.version_row.get_model()
        selected = self.page.version_row.get_selected()
        version = (
            model.get_string(selected)
            if model and selected < model.get_n_items()
            else None
        )

        install_id = None
        if version:
            try:
                install_id, _ = self.service.resolve(
                    profile, self.page.loader, version
                )
            except Exception:
                install_id = None
        ready = bool(install_id) and install_id in self.installed_ids

        title = profile or config.cfg.app.name
        if self.title_widget.get_title() != title:
            self.title_widget.set_title(title)
        self.stack.set_visible_child_name("main" if profile else "empty")
        self.page.set_state(
            version,
            install_id,
            ready,
            loading=not self.page.version_row.get_sensitive(),
        )
        self.page.set_mods(self.service.mods_for(profile), self.toggle_mod)
        self.page.set_resourcepacks(
            self.service.resourcepacks_for(profile),
            self.toggle_resourcepack,
        )
        self.actions.folder.set_sensitive(bool(profile))
        self.actions.set_ready(ready)
        self.actions.install.set_sensitive(
            bool(profile and install_id) and not self.busy
        )
        self.actions.play.set_sensitive(ready and not self.busy)
        self.page.switcher.set_sensitive(not self.busy)
        self.page.version_row.set_sensitive(bool(version) and not self.busy)

    def set_busy(self, busy: bool, with_progress: bool = False) -> None:
        self.busy = busy
        self.actions.set_busy(busy, with_progress)
        self.refresh_state()

    def new_profile(self) -> None:
        """Show dialog to choose between empty profile or modpack."""
        dialog = Adw.AlertDialog(
            heading=i18n.cfg.new_profile,
            body=i18n.cfg.new_profile_choose,
        )
        dialog.add_response("cancel", i18n.cfg.cancel)
        dialog.add_response("empty", i18n.cfg.empty_profile)
        dialog.add_response("modpack", i18n.cfg.from_modpack)
        dialog.set_response_appearance(
            "modpack", Adw.ResponseAppearance.SUGGESTED
        )
        dialog.set_default_response("modpack")
        dialog.set_close_response("cancel")

        def on_response(_dialog, response: str) -> None:
            if response == "empty":
                self._new_empty_profile()
            elif response == "modpack":
                self._new_from_modpack()

        dialog.connect("response", on_response)
        dialog.present(self)

    def _new_empty_profile(self) -> None:
        ask_name(
            self,
            i18n.cfg.new_profile,
            i18n.cfg.new_profile_name_body,
            i18n.cfg.create,
            lambda name: (
                bool(name)
                and name not in {".", ".."}
                and not any(c in name for c in "/\\")
                and name not in self.service.profiles()
            ),
            self._create_profile,
        )

    def _new_from_modpack(self) -> None:
        ModpackDialog(self, self.service, self._on_modpack_created).present()

    def _on_modpack_created(
        self, profile_name: str, minecraft_version: str | None
    ) -> None:
        if minecraft_version:
            self.preferred_version = minecraft_version
        self.reload_profiles(profile_name)
        self.toast(i18n.t("profile_created_modpack", name=profile_name))

    def _create_profile(self, name: str) -> None:
        self.service.create_profile(name)
        self.reload_profiles(name)
        self.toast(i18n.t("profile_created", name=name))

    def delete_profile(self, name: str) -> None:
        """Confirm and delete a profile."""
        dialog = Adw.AlertDialog(
            heading=i18n.cfg.delete_profile,
            body=i18n.t("delete_profile_body", name=name),
        )
        dialog.add_response("cancel", i18n.cfg.cancel)
        dialog.add_response("delete", i18n.cfg.delete)
        dialog.set_response_appearance(
            "delete", Adw.ResponseAppearance.DESTRUCTIVE
        )
        dialog.set_close_response("cancel")
        dialog.connect(
            "response",
            lambda _d, r: self._delete_profile(name) if r == "delete" else None,
        )
        dialog.present(self)

    def _delete_profile(self, name: str) -> None:
        self.service.delete_profile(name)
        self.reload_profiles()
        self.toast(i18n.t("profile_deleted", name=name))

    def rename_profile(self, name: str) -> None:
        """Rename a profile directory."""
        ask_name(
            self,
            i18n.cfg.rename_profile,
            i18n.t("rename_profile_body", name=name),
            i18n.cfg.rename,
            lambda new_name: (
                bool(new_name)
                and new_name not in {".", ".."}
                and not any(c in new_name for c in "/\\")
                and new_name not in self.service.profiles()
            ),
            lambda new_name: self._rename_profile(name, new_name),
            initial_value=name,
        )

    def _rename_profile(self, old_name: str, new_name: str) -> None:
        self.service.rename_profile(old_name, new_name)
        self.reload_profiles(new_name)
        self.toast(i18n.t("profile_renamed", name=new_name))

    def open_instance_folder(self) -> None:
        profile = self.profiles.selected()
        if profile:
            open_folder(self, self.service.directory_for(profile))

    def open_modrinth_dialog(self) -> None:
        profile = self.profiles.selected()
        version = self.page.version
        loader = self.page.loader
        if not profile or not version or loader == config.cfg.loaders.vanilla:
            return
        ModrinthDialog(
            self, profile, loader, version, self.service, self.refresh_state
        ).present()

    def open_resourcepack_dialog(self) -> None:
        profile = self.profiles.selected()
        if not profile:
            return
        ResourcePackDialog(
            self, profile, self.service, self.refresh_state
        ).present()

    def install_clicked(self) -> None:
        profile, version, loader = (
            self.profiles.selected(),
            self.page.version,
            self.page.loader,
        )
        if not profile or not version:
            return
        self.actions.set_status(i18n.t("installing", version=version))
        self.set_busy(True, with_progress=True)
        callback = {
            "setStatus": lambda text: GLib.idle_add(
                self.actions.set_status, text
            ),
            "setProgress": lambda value: GLib.idle_add(
                self.actions.set_progress, value, self.progress_max
            ),
            "setMax": self._set_progress_max,
        }
        run_async(
            lambda: self.service.install(
                profile,
                version,
                loader,
                self.service.resolve(profile, loader, version)[1],
                callback,
            ),
            self._install_done,
        )

    def _set_progress_max(self, maximum: int) -> None:
        GLib.idle_add(setattr, self, "progress_max", max(maximum, 1))

    def _install_done(
        self, install_id: str | None, error: Exception | None
    ) -> None:
        self.set_busy(False)
        if error:
            self.actions.set_status(i18n.t("error", message=error))
            self.toast(i18n.t("installation_failed", error=error))
            return
        self.preferred_version = self.page.version
        self.actions.set_status(f"{install_id} {i18n.cfg.installed_suffix}")
        self.toast(f"{install_id} {i18n.cfg.installed_suffix}")

    def toggle_mod(self, filename: str) -> None:
        """Toggle a mod file for the current profile."""
        profile = self.profiles.selected()
        if profile:
            self.service.toggle_mod(profile, filename)
            self.refresh_state()

    def delete_mod(self, filename: str) -> None:
        """Confirm and delete a single mod file."""
        profile = self.profiles.selected()
        if not profile:
            return
        dialog = Adw.AlertDialog(
            heading=i18n.cfg.delete_mod_heading,
            body=i18n.t("delete_mod_body", filename=filename),
        )
        dialog.add_response("cancel", i18n.cfg.cancel)
        dialog.add_response("delete", i18n.cfg.delete)
        dialog.set_response_appearance(
            "delete", Adw.ResponseAppearance.DESTRUCTIVE
        )
        dialog.set_close_response("cancel")
        dialog.connect(
            "response",
            lambda _d, r: (
                self._delete_mod(profile, filename) if r == "delete" else None
            ),
        )
        dialog.present(self)

    def _delete_mod(self, profile: str, filename: str) -> None:
        self.service.delete_mod(profile, filename)
        self.refresh_state()
        self.toast(i18n.t("mod_deleted", filename=filename))

    def toggle_resourcepack(self, filename: str) -> None:
        """Toggle a resource pack file for the current profile."""
        profile = self.profiles.selected()
        if profile:
            self.service.toggle_resourcepack(profile, filename)
            self.refresh_state()

    def delete_resourcepack(self, filename: str) -> None:
        """Confirm and delete a single resource pack file."""
        profile = self.profiles.selected()
        if not profile:
            return
        dialog = Adw.AlertDialog(
            heading=i18n.cfg.delete_resourcepack_heading,
            body=i18n.t("delete_resourcepack_body", filename=filename),
        )
        dialog.add_response("cancel", i18n.cfg.cancel)
        dialog.add_response("delete", i18n.cfg.delete)
        dialog.set_response_appearance(
            "delete", Adw.ResponseAppearance.DESTRUCTIVE
        )
        dialog.set_close_response("cancel")
        dialog.connect(
            "response",
            lambda _d, r: (
                self._delete_resourcepack(profile, filename)
                if r == "delete"
                else None
            ),
        )
        dialog.present(self)

    def _delete_resourcepack(self, profile: str, filename: str) -> None:
        self.service.delete_resourcepack(profile, filename)
        self.refresh_state()
        self.toast(i18n.t("resourcepack_deleted", filename=filename))

    def play_clicked(self) -> None:
        profile, install_id = self.profiles.selected(), self.page.install_id
        if not profile or not install_id:
            return
        user = self.accounts.users.current()
        self.actions.set_status(i18n.t("running", install_id=install_id))
        self.set_busy(True)
        run_async(
            lambda: self.service.launch(profile, install_id, user),
            self._play_done,
        )

    def _play_done(self, _result, error: Exception | None) -> None:
        self.set_busy(False)
        if error:
            self.actions.set_status(i18n.t("error", message=error))
            self.toast(i18n.t("launch_failed", error=error))
        else:
            self.actions.set_status(i18n.cfg.minecraft_closed)


class LauncherApp(Adw.Application):
    """Application entry point."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.connect("activate", self.on_activate)

    def on_activate(self, app: Adw.Application) -> None:
        load_css()
        root = MinecraftService.default_root()
        settings = Settings(root / config.cfg.files.state_file)
        i18n.init(settings)
        LauncherWindow(
            MinecraftService(root),
            UserManager(settings),
            settings,
            application=app,
        ).present()
