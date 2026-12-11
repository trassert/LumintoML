"""Modpack search and install dialog."""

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
from modules.modrinth_dialog import _ModrinthSearchBase  # noqa: E402
from modules.utils import run_async  # noqa: E402

if TYPE_CHECKING:
    from collections.abc import Callable

    from modules.data import MinecraftService


class ModpackDialog(_ModrinthSearchBase):
    """Modrinth modpack search and install dialog."""

    def __init__(
        self,
        parent: Gtk.Widget,
        service: MinecraftService,
        on_created: Callable[[str, str | None], None],
    ):
        super().__init__(parent, "Browse Modpacks", service)
        self.on_created = on_created
        self._updating = False
        self._initial_load = True

        self.loader = config.cfg.loaders.list[1][0]
        self.version = config.cfg.modpack.default_version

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
        loader_changed = False
        if loader_item:
            new_loader = loader_item.get_string()
            loader_changed = new_loader != self.loader
            self.loader = new_loader
        if ver_item:
            self.version = ver_item.get_string()
        self.offset = 0
        self._do_search()
        if loader_item:
            self._load_versions(loader_changed)

    def _load_versions(self, loader_changed: bool = False) -> None:
        run_async(
            lambda: self.service.versions_for(self.loader),
            lambda v, _: self._versions_loaded(v or [], loader_changed),
        )

    def _versions_loaded(
        self, versions: list[str], loader_changed: bool = False
    ) -> None:
        """Apply the version model without re-triggering the filter handler."""
        self._updating = True
        model = Gtk.StringList.new(versions)
        self.version_row.set_model(model)
        self.version_row.set_expression(
            Gtk.PropertyExpression.new(Gtk.StringObject, None, "string")
        )
        self.version_row.set_sensitive(bool(versions))
        if versions:
            # On initial load, use default version if available; otherwise first
            # On loader change, reset to first version
            if self._initial_load:
                if self.version in versions:
                    self.version_row.set_selected(versions.index(self.version))
                else:
                    self.version_row.set_selected(0)
                    self.version = versions[0]
                self._initial_load = False
            elif loader_changed:
                self.version_row.set_selected(0)
                self.version = versions[0]
            else:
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
