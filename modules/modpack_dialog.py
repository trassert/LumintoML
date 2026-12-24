"""Modpack search and install dialog."""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Pango", "1.0")

import minecraft_launcher_lib as mcl  # noqa: E402
from gi.repository import Adw, GLib, Gtk, Pango  # noqa: E402

from modules import config, i18n  # noqa: E402
from modules.modrinth import ModrinthError  # noqa: E402
from modules.modrinth_dialog import _ModrinthSearchBase  # noqa: E402
from modules.responsive import responsive  # noqa: E402
from modules.utils import run_async  # noqa: E402

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from modules.minecraft_service import MinecraftService


class ModpackDialog(_ModrinthSearchBase):
    """Modrinth modpack search and install dialog."""

    def __init__(
        self,
        parent: Gtk.Widget,
        service: MinecraftService,
        on_created: Callable[[str, str | None], None],
    ):
        super().__init__(parent, i18n.cfg.browse_modpacks, service)
        self.install_action_label = i18n.cfg.install_modpack
        self.on_created = on_created
        self.loader = config.cfg.loaders.fabric
        self.version: str | None = None
        self._updating = False
        self._cancel = False
        self._created_profile: str | None = None

        loaders = [
            loader[0]
            for loader in config.cfg.loaders.list
            if loader[0] != config.cfg.loaders.vanilla
        ]
        self.loader_row = Adw.ComboRow(title=i18n.cfg.mod_loader)
        self.loader_row.set_model(Gtk.StringList.new(loaders))
        self.loader_row.set_expression(
            Gtk.PropertyExpression.new(Gtk.StringObject, None, "string")
        )
        self.loader_row.connect("notify::selected", self._on_filter_changed)

        self.version_row = Adw.ComboRow(title=i18n.cfg.minecraft_version)
        self.version_row.set_model(Gtk.StringList.new([]))
        self.version_row.set_expression(
            Gtk.PropertyExpression.new(Gtk.StringObject, None, "string")
        )
        self.version_row.set_enable_search(True)
        self.version_row.set_sensitive(False)
        self.version_row.connect("notify::selected", self._on_filter_changed)

        filters = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL,
            spacing=config.cfg.layout.group_spacing,
            homogeneous=True,
        )
        loader_group = Adw.PreferencesGroup()
        loader_group.add(self.loader_row)
        version_group = Adw.PreferencesGroup()
        version_group.add(self.version_row)
        filters.append(loader_group)
        filters.append(version_group)
        self.box.insert_child_after(filters, self.search_entry)

        self.status_spinner = Adw.Spinner(visible=False)
        responsive.bind(
            self.status_spinner,
            width_request=config.cfg.layout.spinner_size,
            height_request=config.cfg.layout.spinner_size,
        )
        self.install_label = Gtk.Label(
            label="",
            xalign=0,
            hexpand=True,
            ellipsize=Pango.EllipsizeMode.END,
        )
        self.install_label.add_css_class("dim-label")
        self.cancel_btn = Gtk.Button(label=i18n.cfg.cancel, visible=False)
        self.cancel_btn.add_css_class("flat")
        self.cancel_btn.add_css_class("destructive-action")
        self.cancel_btn.connect("clicked", self._on_cancel)
        self.progress = Gtk.ProgressBar(visible=False)
        self.progress.add_css_class("osd")
        self.progress_max = 1
        row = Gtk.Box(spacing=config.cfg.layout.row_spacing)
        row.append(self.status_spinner)
        row.append(self.install_label)
        row.append(self.cancel_btn)
        status_box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=config.cfg.layout.popover_spacing,
            margin_top=config.cfg.layout.popover_margin,
            margin_start=config.cfg.layout.popover_margin,
            margin_end=config.cfg.layout.popover_margin,
            margin_bottom=config.cfg.layout.popover_margin,
        )
        status_box.append(row)
        status_box.append(self.progress)
        self.status_box = status_box
        self.status_box.set_visible(False)
        self.box.append(status_box)

        self._load_versions()

    def _load_versions(self) -> None:
        """Load Minecraft versions supported by the selected loader."""
        run_async(
            lambda: self.service.versions_for(self.loader),
            self._versions_loaded,
        )

    def _versions_loaded(
        self, versions: list[str] | None, _error: Exception | None
    ) -> None:
        """Fill the version filter and search with the resulting selection."""
        versions = versions or []
        self._updating = True
        self.version_row.set_model(Gtk.StringList.new(versions))
        self.version_row.set_sensitive(bool(versions))
        if versions:
            index = (
                versions.index(self.version) if self.version in versions else 0
            )
            self.version_row.set_selected(index)
            self.version = versions[index]
        self._updating = False
        self.offset = 0
        self._do_search()

    def _on_filter_changed(self, *_args) -> None:
        """React to loader and version filter changes."""
        if self._updating:
            return
        loader_item = self.loader_row.get_selected_item()
        if loader_item and loader_item.get_string() != self.loader:
            self.loader = loader_item.get_string()
            self._load_versions()
            return
        version_item = self.version_row.get_selected_item()
        if version_item:
            self.version = version_item.get_string()
        self.offset = 0
        self._do_search()

    def _fetch(self, offset: int) -> dict:
        """Fetch matching modpacks."""
        return self.modrinth.search(
            config.cfg.modrinth.project_types.modpack,
            self.query,
            offset,
            self.loader,
            self.version,
        )

    def _on_install(self, hit: dict) -> None:
        """Install a modpack into a new profile."""
        self._install(hit["project_id"], hit["title"], hit.get("icon_url"))

    def _install(
        self, project_id: str, project_title: str, icon_url: str | None = None
    ) -> None:
        """Start an asynchronous modpack installation."""
        self._cancel = False
        self._created_profile = None
        self.status_box.set_visible(True)
        self.status_spinner.set_visible(True)
        self.progress.set_visible(True)
        self.progress.set_fraction(0.0)
        self.progress_max = 1
        self.cancel_btn.set_visible(True)
        self.cancel_btn.set_sensitive(True)
        self.install_label.set_text(
            i18n.t("installing_modpack", title=project_title)
        )
        callback = {
            "setStatus": lambda text: self._report(
                self.install_label.set_text, text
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
        self.install_label.set_text(i18n.cfg.cancelling)

    def _report(self, function: Callable, *args) -> None:
        """Schedule a UI update, aborting the install when cancelled."""
        if self._cancel:
            raise InterruptedError("Cancelled")
        GLib.idle_add(function, *args)

    def _set_progress(self, value: int) -> None:
        """Update the install progress bar."""
        self.progress.set_fraction(value / self.progress_max)

    def _set_progress_max(self, maximum: int) -> None:
        """Store the install progress maximum."""
        self.progress_max = max(maximum, 1)

    def _create_profile(
        self,
        project_id: str,
        project_title: str,
        icon_url: str | None,
        callback: dict,
    ) -> tuple[str, str | None]:
        """Create a profile and install the modpack into it."""
        versions_data = self.modrinth.versions(
            project_id, self.loader, self.version
        )
        if not versions_data:
            raise ModrinthError(project_id)
        version_id = versions_data[0]["id"]
        safe_name = self.service.profiles.unique_name(
            "".join(c for c in project_title if c not in "/\\")
        )
        directory = self.service.profiles.create(safe_name)
        self._created_profile = safe_name
        mrpack_path = self.modrinth.download_modpack_version(
            version_id, directory
        )
        try:
            profile_dir = str(directory)
            index = self.modrinth.read_modpack_index(mrpack_path)
            dependencies = index.get(config.cfg.mrpack.dependencies, {})
            minecraft_version = dependencies.get(
                config.cfg.mrpack.minecraft_dependency
            )
            detected_loader = next(
                (
                    loader
                    for key, loader in config.cfg.mrpack.loaders.items()
                    if key in dependencies
                ),
                config.cfg.loaders.vanilla,
            )
            mcl.mrpack.install_mrpack(
                mrpack_path,
                profile_dir,
                profile_dir,
                callback,
                {
                    config.cfg.mrpack.skip_dependencies_key: True,
                },
            )
            self.service.profiles.set_loader(safe_name, detected_loader)
            if minecraft_version:
                self.service.profiles.set_version(safe_name, minecraft_version)
                self._install_dependencies(
                    directory,
                    minecraft_version,
                    detected_loader,
                    dependencies,
                    callback,
                )
            if icon_url:
                with contextlib.suppress(Exception):
                    icon = self.modrinth.fetch_icon(icon_url)
                    if icon:
                        self.service.profiles.set_icon(safe_name, icon)
        finally:
            if mrpack_path.exists():
                mrpack_path.unlink()
        return safe_name, minecraft_version

    def _install_dependencies(
        self,
        directory: Path,
        minecraft_version: str,
        loader: str,
        dependencies: dict,
        callback: dict,
    ) -> None:
        """Install the Minecraft version and loader of a modpack."""
        profile_dir = str(directory)
        mcl.install.install_minecraft_version(
            minecraft_version, profile_dir, callback=callback
        )
        if loader == config.cfg.loaders.vanilla:
            return
        java = self.service.java_executable(directory, minecraft_version)
        mcl.mod_loader.get_mod_loader(loader).install(
            minecraft_version,
            profile_dir,
            loader_version=self._loader_version(loader, dependencies),
            callback=callback,
            java=java,
        )

    def _loader_version(self, loader: str, dependencies: dict) -> str | None:
        """Return the loader version pinned in the modpack dependencies."""
        for key, value in config.cfg.mrpack.loaders.items():
            if value == loader:
                return dependencies.get(key)
        return None

    def _created(
        self, result: tuple[str, str | None] | None, error: Exception | None
    ) -> None:
        """Report the modpack installation result."""
        self.status_spinner.set_visible(False)
        self.progress.set_visible(False)
        self.cancel_btn.set_visible(False)
        if error:
            self.status_box.set_visible(True)
        if error:
            if self._created_profile:
                self.service.profiles.delete(self._created_profile)
                self._created_profile = None
            if self._cancel:
                self.install_label.set_text(i18n.cfg.install_cancelled)
                GLib.timeout_add(
                    config.cfg.layout.toast_timeout * 1000,
                    self._clear_cancel_status,
                )
            else:
                self.install_label.set_text(i18n.t("error", message=error))
        elif result:
            profile_name, minecraft_version = result
            self.install_label.set_text("")
            self.on_created(profile_name, minecraft_version)
            self.close()

    def _clear_cancel_status(self) -> bool:
        """Hide the cancellation notice once it has had time to be read."""
        if self.install_label.get_text() == i18n.cfg.install_cancelled:
            self.install_label.set_text("")
            self.status_box.set_visible(False)
        return False
