"""Main window and application entry point."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from modules import config, i18n  # noqa: E402
from modules.account_button import AccountButton  # noqa: E402
from modules.action_bar import ActionBar  # noqa: E402
from modules.app_info import AppInfo  # noqa: E402
from modules.content_actions import ContentActions  # noqa: E402
from modules.export_dialog import ExportDialog  # noqa: E402
from modules.instance_actions import InstanceActions  # noqa: E402
from modules.instance_page import InstancePage  # noqa: E402
from modules.minecraft_service import MinecraftService  # noqa: E402
from modules.modrinth_dialog import (  # noqa: E402
    ModrinthDialog,
    ResourcePackDialog,
)
from modules.profile_actions import ProfileActions  # noqa: E402
from modules.responsive import responsive  # noqa: E402
from modules.settings import Settings  # noqa: E402
from modules.settings_dialog import SettingsDialog  # noqa: E402
from modules.sidebar import ProfileSidebar  # noqa: E402
from modules.users import UserManager  # noqa: E402
from modules.utils import (  # noqa: E402
    open_folder,
    run_async,
    set_accessible_label,
)


def load_css() -> None:
    """Load the application stylesheet and UI scale provider."""
    provider = Gtk.CssProvider()
    try:
        provider.load_from_path(str(config.ROOT / config.cfg.files.style))
    except GLib.Error:
        return
    Gtk.StyleContext.add_provider_for_display(
        Gdk.Display.get_default(),
        provider,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
    )
    responsive.install()


class LauncherWindow(Adw.ApplicationWindow):
    """Main window: sidebar + instance page + action bar."""

    def __init__(
        self,
        service: MinecraftService,
        users: UserManager,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.service = service
        self.settings = service.settings
        self.busy = False
        self.installed_ids: set[str] = set()
        self.loader_version: str | None = None
        self._resolve_key: tuple | None = None
        self._resolved: tuple[str | None, str | None] = (None, None)
        self._compatibility_key: tuple | None = None
        self._sidebar_pinned = True
        self.settings_dialog: SettingsDialog | None = None
        self.profile_actions = ProfileActions(self, self.service)

        self.profiles = ProfileSidebar(
            self.service.profiles,
            self.on_profile_changed,
            self.new_profile,
            self.delete_profile,
            self.rename_profile,
            self.export_profile,
            self.open_profile_folder,
        )
        self.content_actions = ContentActions(
            self,
            self.service,
            self.profiles.selected,
            lambda: self.page.version,
            self.refresh_state,
            self.toast,
            lambda section, names: self.page.set_update_available(
                section, names
            ),
            lambda section, filename: self.page.clear_update(section, filename),
        )

        self.set_default_size(*self.initial_size())
        self.set_title(config.cfg.app.name)
        self.connect("close-request", lambda *_: self.get_application().quit())

        self.page = InstancePage(
            self.on_version_changed,
            self.on_loader_changed_ui,
            self.open_modrinth_dialog,
            self.content_actions.delete_mod,
            self.content_actions.update_mod,
            self.content_actions.change_mod_version,
            self.open_resourcepack_dialog,
            self.content_actions.delete_resourcepack,
            self.content_actions.update_resourcepack,
            self.content_actions.check_updates,
            self.content_actions.update_all,
            self.content_actions.check_dependencies,
            self.content_actions.delete_many,
            self.content_actions.set_enabled_many,
        )
        self.actions = ActionBar(
            self.open_instance_folder, self.install_clicked, self.play_clicked
        )
        self.instance = InstanceActions(
            self.service,
            self.actions,
            self.set_busy,
            self.toast,
            self._installed,
        )
        self.accounts = AccountButton(users)

        self.title_widget = Adw.WindowTitle(
            title=config.cfg.app.name, subtitle=""
        )
        self.sidebar_toggle = Gtk.Button(
            icon_name=config.cfg.icons.sidebar_hide,
            tooltip_text=i18n.cfg.toggle_profiles,
        )
        self.sidebar_toggle.add_css_class("flat")
        self.sidebar_toggle.connect("clicked", self.toggle_sidebar)
        set_accessible_label(self.sidebar_toggle, i18n.cfg.toggle_profiles)
        self.menu_button = Gtk.MenuButton(
            icon_name=config.cfg.icons.primary_menu,
            tooltip_text=i18n.cfg.main_menu,
            primary=True,
        )
        self.menu_button.set_menu_model(self._build_primary_menu())
        set_accessible_label(self.menu_button, i18n.cfg.main_menu)

        header = Adw.HeaderBar(title_widget=self.title_widget)
        header.pack_start(self.sidebar_toggle)
        header.pack_end(self.menu_button)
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

        self.content_clamp = Adw.Clamp(
            maximum_size=config.cfg.layout.content_max_width,
            child=self.page,
        )
        responsive.bind(
            self.content_clamp,
            maximum_size=config.cfg.layout.content_max_width,
        )
        scroll = Gtk.ScrolledWindow(
            child=self.content_clamp,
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
            margin_start=config.cfg.window.margin,
            margin_end=config.cfg.window.margin,
            margin_top=config.cfg.window.margin_top,
            margin_bottom=config.cfg.window.margin_bottom,
        )
        responsive.bind(
            island,
            maximum_size=config.cfg.window.island_max_width,
            margin_start=config.cfg.window.margin,
            margin_end=config.cfg.window.margin,
            margin_top=config.cfg.window.margin_top,
            margin_bottom=config.cfg.window.margin_bottom,
        )
        content = Adw.ToolbarView()
        content.add_top_bar(header)
        content.set_content(self.stack)
        content.add_bottom_bar(island)
        content.set_bottom_bar_style(Adw.ToolbarStyle.FLAT)

        self.split = Adw.OverlaySplitView(
            sidebar=self.profiles,
            content=content,
            min_sidebar_width=config.cfg.window.sidebar_min_width,
            max_sidebar_width=config.cfg.window.sidebar_max_width,
            pin_sidebar=True,
        )
        responsive.bind(
            self.split,
            min_sidebar_width=config.cfg.window.sidebar_min_width,
            max_sidebar_width=config.cfg.window.sidebar_max_width,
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

    def _build_primary_menu(self) -> Gio.Menu:
        """Build the standard primary menu."""
        section = Gio.Menu()
        section.append(i18n.cfg.settings, "app.preferences")
        section.append(i18n.cfg.shortcuts, "app.shortcuts")
        section.append(
            i18n.t("about_app", name=config.cfg.app.name), "app.about"
        )
        menu = Gio.Menu()
        menu.append_section(None, section)
        return menu

    def show_shortcuts(self, *_args) -> None:
        """Show the standard keyboard shortcuts dialog."""
        dialog = Adw.ShortcutsDialog()
        section = Adw.ShortcutsSection(title=i18n.cfg.shortcuts)
        items = (
            (i18n.cfg.new_profile, "app.new-profile"),
            (i18n.cfg.settings, "app.preferences"),
            (i18n.cfg.shortcuts, "app.shortcuts"),
            (i18n.cfg.toggle_profiles, "app.toggle-sidebar"),
            (i18n.cfg.quit, "app.quit"),
        )
        for title, action_name in items:
            section.add(Adw.ShortcutsItem(title=title, action_name=action_name))
        dialog.add(section)
        dialog.present(self)

    def show_about(self, *_args) -> None:
        """Show the standard About dialog."""
        info = AppInfo()
        dialog = Adw.AboutDialog(
            application_name=config.cfg.app.name,
            application_icon=config.cfg.app.id,
            developer_name=i18n.t(
                "developer_credit", name=config.cfg.app.developer
            ),
            version=i18n.t(
                "version_with_source",
                version=info.version or i18n.cfg.unknown,
                source=info.source_label(),
            ),
        )
        dialog.add_link(i18n.cfg.source_code, config.cfg.app.source_url)
        dialog.present(self)

    def initial_size(self) -> tuple[int, int]:
        """Return an initial window size adapted to the primary monitor."""
        width, height = config.cfg.window.size
        try:
            display = Gdk.Display.get_default()
            if display is None:
                return width, height
            monitors = display.get_monitors()
            if not monitors or monitors.get_n_items() == 0:
                return width, height
            monitor = monitors.get_item(0)
            if monitor is None:
                return width, height
            geometry = monitor.get_geometry()
            if geometry.width <= 0:
                return width, height
        except Exception:
            return width, height
        ratio = geometry.width / config.cfg.window.reference_width
        factor = min(
            max(ratio, config.cfg.window.min_size_scale),
            config.cfg.window.max_size_scale,
        )
        return round(width * factor), round(height * factor)

    def toast(self, text: str) -> None:
        """Show a transient notification."""
        self.toasts.add_toast(
            Adw.Toast(title=text, timeout=config.cfg.layout.toast_timeout)
        )

    def _sync_toggle_icon(self, *_args) -> None:
        """Keep the sidebar toggle icon in sync with visibility."""
        shown = self.split.get_show_sidebar()
        self.sidebar_toggle.set_icon_name(
            config.cfg.icons.sidebar_hide
            if shown
            else config.cfg.icons.sidebar_show
        )

    def open_settings(self, *_args) -> None:
        """Open the settings window."""
        if self.settings_dialog is None:
            self.settings_dialog = SettingsDialog(
                self, self.settings, self.refresh_strings
            )
            self.settings_dialog.connect("close-request", self._settings_closed)
        self.settings_dialog.present()

    def _settings_closed(self, *_args) -> bool:
        """Forget the closed settings window."""
        self.settings_dialog = None
        return False

    def toggle_sidebar(self, _button) -> None:
        """Show or hide the sidebar."""
        shown = not self.split.get_show_sidebar()
        self.split.set_show_sidebar(shown)
        if not self.split.get_collapsed():
            self._sidebar_pinned = shown

    def refresh_strings(self) -> None:
        """Re-apply translated text to persistent widgets after a locale change."""
        self.sidebar_toggle.set_tooltip_text(i18n.cfg.toggle_profiles)
        set_accessible_label(self.sidebar_toggle, i18n.cfg.toggle_profiles)
        self.menu_button.set_tooltip_text(i18n.cfg.main_menu)
        set_accessible_label(self.menu_button, i18n.cfg.main_menu)
        self.menu_button.set_menu_model(self._build_primary_menu())
        self.empty.set_title(i18n.cfg.no_profile_selected)
        self.empty.set_description(i18n.cfg.new_profile_desc)
        self.empty_button.set_label(i18n.cfg.new_profile)
        if self.settings_dialog:
            self.settings_dialog.apply_labels()
        if not self.busy:
            self.actions.set_status(i18n.cfg.ready)
        self.page.apply_labels()
        self.actions.apply_labels()
        self.profiles.apply_labels()
        self.accounts.apply_labels()
        self.refresh_state()

    def reload_profiles(self, select: str | None = None) -> None:
        """Reload the sidebar and refresh the current instance."""
        self.profiles.reload(self.service.profiles.all(), select)
        self.refresh_state()

    def on_profile_changed(self) -> None:
        """Restore the saved loader and version of the selected profile."""
        self.page.collapse_content()
        profile = self.profiles.selected()
        loader = self.service.profiles.loader(profile)
        if profile and loader != self.page.loader:
            self.page.set_loader(loader)
        else:
            self.page.select_version(
                self.service.profiles.version(profile),
                self.service.installed(profile),
            )
            self.refresh_state()

    def on_version_changed(self) -> None:
        """Save and refresh the version selected for the profile."""
        self.refresh_state()
        profile = self.profiles.selected()
        if profile and self.page.version:
            self.service.profiles.set_version(profile, self.page.version)

    def on_loader_changed_ui(self) -> None:
        """Persist the loader and reload available versions."""
        profile = self.profiles.selected()
        if profile:
            self.service.profiles.set_loader(profile, self.page.loader)
        self.load_versions()

    def load_versions(self) -> None:
        """Load available versions for the active loader."""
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
        """Apply loaded versions to the instance page."""
        if error:
            self.page.set_state(None, None, False, loading=False)
            self.toast(i18n.t("could_not_load_versions", error=error))
            return
        profile = self.profiles.selected()
        self.installed_ids = self.service.installed(profile)
        self.page.set_versions(
            loader,
            versions or [],
            self.service.profiles.version(profile),
            self.installed_ids,
        )
        self.refresh_state()

    def refresh_state(self) -> None:
        """Refresh instance status, content and action availability."""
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

        loader = self.page.loader
        key = (
            profile,
            loader,
            version,
            frozenset(self.installed_ids),
        )
        if key != self._resolve_key:
            self._resolve_key = key
            self._resolved = (None, None)
            if profile and version:
                run_async(
                    lambda: self.service.resolve(profile, loader, version),
                    lambda result, error: self._store_resolved(
                        key, result, error
                    ),
                )
        install_id, self.loader_version = self._resolved
        ready = bool(install_id) and install_id in self.installed_ids

        title = profile or config.cfg.app.name
        if self.title_widget.get_title() != title:
            self.title_widget.set_title(title)
        self.profiles.refresh_metadata(profile)
        self.stack.set_visible_child_name("main" if profile else "empty")
        self.page.set_state(
            version,
            install_id,
            ready,
            loading=not self.page.version_row.get_sensitive(),
            loader_version=self.loader_version,
        )
        mods = self.service.content.mods(profile)
        resourcepacks = self.service.content.resourcepacks(profile)
        self.page.set_mods(profile, mods, self.content_actions.toggle_mod)
        self.page.set_resourcepacks(
            profile, resourcepacks, self.content_actions.toggle_resourcepack
        )
        self._check_compatibility(profile, version, mods, resourcepacks)
        self.actions.folder.set_sensitive(bool(profile))
        self.actions.set_ready(ready)
        self.actions.install.set_sensitive(
            bool(profile and install_id) and not self.busy
        )
        self.actions.play.set_sensitive(ready and not self.busy)
        self.page.switcher.set_sensitive(not self.busy)
        self.page.version_row.set_sensitive(bool(version) and not self.busy)

    def _store_resolved(
        self,
        key: tuple,
        result: tuple[str, str] | None,
        error: Exception | None,
    ) -> None:
        """Apply resolved install info if the selection is still current."""
        if key != self._resolve_key:
            return
        self._resolved = result if result and not error else (None, None)
        self.refresh_state()

    def _check_compatibility(
        self,
        profile: str | None,
        version: str | None,
        mods: list[dict],
        resourcepacks: list[dict],
    ) -> None:
        """Check content compatibility when the profile or version changes."""
        if not profile or not version:
            self._compatibility_key = None
            for section in (
                config.cfg.content.sections.mods,
                config.cfg.content.sections.resourcepacks,
            ):
                self.page.set_incompatibilities(section, {})
            return
        sections = {
            config.cfg.content.sections.mods: mods,
            config.cfg.content.sections.resourcepacks: resourcepacks,
        }
        key = (
            profile,
            version,
            *(
                tuple(
                    (item["filename"], item.get("version_id")) for item in items
                )
                for items in sections.values()
            ),
        )
        if key == self._compatibility_key:
            return
        self._compatibility_key = key
        for section in sections:
            self.page.set_incompatibilities(section, {})
        run_async(
            lambda: {
                section: self.service.content.incompatibilities(
                    profile, section, version
                )
                for section in sections
            },
            lambda result, error: self._compatibilities_loaded(
                key, result, error
            ),
        )

    def _compatibilities_loaded(
        self, key: tuple, result: dict | None, error: Exception | None
    ) -> None:
        """Apply compatibility results if they still match the active profile."""
        if error or key != self._compatibility_key or result is None:
            return
        for section, incompatibilities in result.items():
            self.page.set_incompatibilities(section, incompatibilities)

    def set_busy(self, busy: bool, with_progress: bool = False) -> None:
        """Toggle the busy state of the window."""
        self.busy = busy
        self.actions.set_busy(busy, with_progress)
        self.refresh_state()

    def new_profile(self) -> None:
        """Show the profile creation dialog."""
        self.profile_actions.choose(
            self._profile_created, self._on_modpack_created
        )

    def _profile_created(self, name: str) -> None:
        """Select and announce a new empty profile."""
        self.reload_profiles(name)
        self.toast(i18n.t("profile_created", name=name))

    def _on_modpack_created(
        self, profile_name: str, _minecraft_version: str | None
    ) -> None:
        """Select and announce a profile created from a modpack."""
        self.reload_profiles(profile_name)
        self.toast(i18n.t("profile_created_modpack", name=profile_name))

    def delete_profile(self, name: str) -> None:
        """Confirm and delete a profile."""
        self.profile_actions.delete(name, self._profile_deleted)

    def _profile_deleted(self, name: str) -> None:
        """Reload after a profile was deleted."""
        self.reload_profiles()
        self.toast(i18n.t("profile_deleted", name=name))

    def rename_profile(self, name: str) -> None:
        """Prompt for a new profile name."""
        self.profile_actions.rename(name, self._profile_renamed)

    def _profile_renamed(self, name: str) -> None:
        """Reload after a profile was renamed."""
        self.reload_profiles(name)
        self.toast(i18n.t("profile_renamed", name=name))

    def export_profile(self, name: str) -> None:
        """Open the export dialog for a profile."""
        author = self.accounts.users.current().get("name", "")
        ExportDialog(
            self, self.service, name, self.toast, author=author
        ).present()

    def open_profile_folder(self, name: str) -> None:
        """Open the directory of a specific profile."""
        open_folder(self, self.service.profiles.directory(name))

    def open_instance_folder(self) -> None:
        """Open the selected profile directory."""
        profile = self.profiles.selected()
        if profile:
            open_folder(self, self.service.profiles.directory(profile))

    def open_modrinth_dialog(self) -> None:
        """Open the mod browser for the selected instance."""
        profile = self.profiles.selected()
        version = self.page.version
        loader = self.page.loader
        if not profile or not version or loader == config.cfg.loaders.vanilla:
            return
        ModrinthDialog(
            self, profile, loader, version, self.service, self.refresh_state
        ).present()

    def open_resourcepack_dialog(self) -> None:
        """Open the resource pack browser."""
        profile = self.profiles.selected()
        if not profile:
            return
        ResourcePackDialog(
            self, profile, self.service, self.refresh_state
        ).present()

    def install_clicked(self) -> None:
        """Install the selected version."""
        profile = self.profiles.selected()
        version = self.page.version
        if profile and version and self.loader_version:
            self.instance.install(
                profile, version, self.page.loader, self.loader_version
            )

    def _installed(self, _install_id: str) -> None:
        """Remember the installed version for the current profile."""
        profile = self.profiles.selected()
        if profile and self.page.version:
            self.service.profiles.set_version(profile, self.page.version)

    def play_clicked(self) -> None:
        """Launch the selected instance."""
        profile = self.profiles.selected()
        install_id = self.page.install_id
        if profile and install_id:
            self.instance.play(
                profile, install_id, self.accounts.users.current()
            )


class LauncherApp(Adw.Application):
    """Application entry point."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.window: LauncherWindow | None = None
        self.connect("activate", self.on_activate)
        self.connect("startup", self.on_startup)
        for name, handler in (
            ("new-profile", self._new_profile),
            ("preferences", self._preferences),
            ("shortcuts", self._shortcuts),
            ("about", self._about),
            ("toggle-sidebar", self._toggle_sidebar),
            ("quit", self.quit),
        ):
            action = Gio.SimpleAction.new(name, None)
            action.connect(
                "activate", lambda *_args, callback=handler: callback()
            )
            self.add_action(action)

    def on_startup(self, _app: Adw.Application) -> None:
        """Register application keyboard shortcuts."""
        for action, accels in (
            ("app.new-profile", ["<Control>n"]),
            ("app.preferences", ["<Control>comma"]),
            ("app.shortcuts", ["<Control>question", "F1"]),
            ("app.toggle-sidebar", ["F9"]),
            ("app.quit", ["<Control>q"]),
        ):
            self.set_accels_for_action(action, accels)

    def _new_profile(self) -> None:
        if self.window:
            self.window.new_profile()

    def _preferences(self) -> None:
        if self.window:
            self.window.open_settings()

    def _shortcuts(self) -> None:
        if self.window:
            self.window.show_shortcuts()

    def _about(self) -> None:
        if self.window:
            self.window.show_about()

    def _toggle_sidebar(self) -> None:
        if self.window:
            self.window.toggle_sidebar(None)

    def on_activate(self, app: Adw.Application) -> None:
        """Create or present the main window."""
        if self.window is not None:
            self.window.present()
            return
        root = MinecraftService.default_root()
        settings = Settings(root / config.cfg.files.state_file)
        i18n.init(settings)
        responsive.load(settings)
        load_css()
        self.window = LauncherWindow(
            MinecraftService(root, settings),
            UserManager(settings),
            application=app,
        )
        self.window.present()
