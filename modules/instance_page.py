"""Instance page widget for version/loader/mod/resourcepack management."""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Pango", "1.0")

from gi.repository import Adw, GLib, Gtk, Pango  # noqa: E402

from modules import config, i18n  # noqa: E402
from modules.utils import pixbuf_from_bytes  # noqa: E402

if TYPE_CHECKING:
    from collections.abc import Callable


class InstancePage(Gtk.Box):
    """Loader, version, mods, resourcepacks and installed state of one instance."""

    def __init__(
        self,
        on_version_changed: Callable,
        on_loader_changed: Callable,
        on_add_mod: Callable,
        on_delete_mod: Callable[[str], None],
        on_update_mod: Callable[[str], None],
        on_add_resourcepack: Callable,
        on_delete_resourcepack: Callable[[str], None],
        on_update_resourcepack: Callable[[str], None],
    ):
        super().__init__(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=config.cfg.layout.content_spacing,
            margin_top=config.cfg.layout.content_margin,
            margin_bottom=config.cfg.layout.content_margin,
            margin_start=config.cfg.layout.content_margin_side,
            margin_end=config.cfg.layout.content_margin_side,
        )
        self.loader = config.cfg.loaders.vanilla
        self.version: str | None = None
        self.install_id: str | None = None
        self.on_loader_changed = on_loader_changed
        self.on_version_changed = on_version_changed
        self.on_add_mod = on_add_mod
        self.on_delete_mod = on_delete_mod
        self.on_update_mod = on_update_mod
        self.on_add_resourcepack = on_add_resourcepack
        self.on_delete_resourcepack = on_delete_resourcepack
        self.on_update_resourcepack = on_update_resourcepack
        self._render_cache: dict[
            tuple[str, str], tuple[tuple, list[Adw.ActionRow]]
        ] = {}
        self._pending_mods: tuple[str | None, list[dict], Callable] | None = (
            None
        )
        self._pending_resourcepacks: (
            tuple[str | None, list[dict], Callable] | None
        ) = None
        self._render_sources: dict[tuple[str, str], int] = {}
        self._render_jobs: dict[tuple[str, str], dict] = {}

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
            "notify::active-name", lambda *_: self._on_loader_changed()
        )

        self.version_row = Adw.ComboRow(title=i18n.cfg.minecraft_version)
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
        self.state_row = Adw.ActionRow(title=i18n.cfg.status)
        self.state_row.add_prefix(self.state_icon)
        self.state_row.add_suffix(self.state_label)

        self.mods_row = Adw.ExpanderRow(title=i18n.cfg.mods, visible=False)
        self.mods_row.set_icon_name(config.cfg.icons.mod)
        self.add_mod_btn = Gtk.Button(
            icon_name=config.cfg.icons.add,
            tooltip_text=i18n.cfg.add_mod,
            valign=Gtk.Align.CENTER,
        )
        self.add_mod_btn.add_css_class("flat")
        self.add_mod_btn.connect("clicked", lambda *_: self.on_add_mod())
        self.mods_row.add_suffix(self.add_mod_btn)
        self._mod_rows: list[Adw.ActionRow] = []

        self.resourcepacks_row = Adw.ExpanderRow(
            title=i18n.cfg.resourcepacks, visible=False
        )
        self.resourcepacks_row.set_icon_name(config.cfg.icons.resourcepack)
        self.mods_row.connect("notify::expanded", self._mods_expanded)
        self.resourcepacks_row.connect(
            "notify::expanded", self._resourcepacks_expanded
        )
        self.add_rp_btn = Gtk.Button(
            icon_name=config.cfg.icons.add,
            tooltip_text=i18n.cfg.add_resourcepack,
            valign=Gtk.Align.CENTER,
        )
        self.add_rp_btn.add_css_class("flat")
        self.add_rp_btn.connect(
            "clicked", lambda *_: self.on_add_resourcepack()
        )
        self.resourcepacks_row.add_suffix(self.add_rp_btn)
        self._resourcepack_rows: list[Adw.ActionRow] = []

        group = Adw.PreferencesGroup()
        group.add(self.version_row)
        group.add(self.state_row)
        group.add(self.mods_row)
        group.add(self.resourcepacks_row)
        self.append(self.switcher)
        self.append(group)

    def set_loader(self, loader: str) -> None:
        """Activate a loader without persisting it."""
        self.switcher.set_active_name(loader)

    def apply_labels(self) -> None:
        """Re-apply translated labels after a locale change."""
        self.version_row.set_title(i18n.cfg.minecraft_version)
        self.state_row.set_title(i18n.cfg.status)
        self.mods_row.set_title(i18n.cfg.mods)
        self.add_mod_btn.set_tooltip_text(i18n.cfg.add_mod)
        self.resourcepacks_row.set_title(i18n.cfg.resourcepacks)
        self.add_rp_btn.set_tooltip_text(i18n.cfg.add_resourcepack)

    def _on_loader_changed(self) -> None:
        """React to a loader selection."""
        self.loader = (
            self.switcher.get_active_name() or config.cfg.loaders.vanilla
        )
        self.on_loader_changed()

    def set_versions(
        self,
        loader: str,
        versions: list[str],
        preferred: str | None,
        installed_ids: set[str] | None = None,
    ) -> None:
        """Populate the version selector."""
        if loader != self.loader:
            return
        self.version_row.set_model(Gtk.StringList.new(versions))
        self.version_row.set_sensitive(bool(versions))
        if versions:
            if preferred and preferred in versions:
                index = versions.index(preferred)
            elif installed_ids and (
                matches := [
                    version for version in versions if version in installed_ids
                ]
            ):
                index = versions.index(matches[0])
            else:
                index = 0
            self.version_row.set_selected(index)

    def set_state(
        self,
        version: str | None,
        install_id: str | None,
        installed: bool,
        loading: bool,
    ) -> None:
        """Update the version status row."""
        self.version, self.install_id = version, install_id
        if loading:
            text, icon = i18n.cfg.loading_versions, config.cfg.icons.download
        elif not version:
            text, icon = (
                i18n.cfg.no_version_available,
                config.cfg.icons.download,
            )
        elif installed:
            text, icon = (
                f"{i18n.cfg.ready_to_play} · {install_id}",
                config.cfg.icons.check,
            )
        else:
            text, icon = (
                f"{i18n.cfg.not_installed} · {install_id}",
                config.cfg.icons.download,
            )

        if self.state_label.get_text() != text:
            self.state_label.set_text(text)
        self.state_icon.set_from_icon_name(icon)
        self.state_label.remove_css_class("success")
        if installed and not loading:
            self.state_label.add_css_class("success")

    def collapse_content(self) -> None:
        """Collapse content lists before switching profiles."""
        for source in self._render_sources.values():
            GLib.source_remove(source)
        self._render_sources.clear()
        self.mods_row.set_expanded(False)
        self.resourcepacks_row.set_expanded(False)

    def _mods_expanded(self, *_args) -> None:
        """Render pending mods when the expander is opened."""
        if self.mods_row.get_expanded() and self._pending_mods:
            profile, mods, on_toggle = self._pending_mods
            self._render(
                profile,
                self.mods_row,
                self._mod_rows,
                mods,
                "mods",
                config.cfg.icons.mod,
                i18n.cfg.no_mods,
                i18n.cfg.update_mod,
                i18n.cfg.delete_mod,
                on_toggle,
                self.on_update_mod,
                self.on_delete_mod,
            )

    def _resourcepacks_expanded(self, *_args) -> None:
        """Render pending resource packs when the expander is opened."""
        if (
            self.resourcepacks_row.get_expanded()
            and self._pending_resourcepacks
        ):
            profile, resourcepacks, on_toggle = self._pending_resourcepacks
            self._render(
                profile,
                self.resourcepacks_row,
                self._resourcepack_rows,
                resourcepacks,
                "resourcepacks",
                config.cfg.icons.resourcepack,
                i18n.cfg.no_resourcepacks,
                i18n.cfg.update_resourcepack,
                i18n.cfg.delete_resourcepack,
                on_toggle,
                self.on_update_resourcepack,
                self.on_delete_resourcepack,
            )

    def set_mods(
        self,
        profile: str | None,
        mods: list[dict],
        on_toggle: Callable[[str], None],
    ) -> None:
        """Render the mod list."""
        self.mods_row.set_visible(self.loader != config.cfg.loaders.vanilla)
        self._pending_mods = (profile, mods, on_toggle)
        self.mods_row.set_subtitle(
            f"{len(mods)} {i18n.cfg.installed_suffix}"
            if mods
            else i18n.cfg.no_mods
        )
        if self.mods_row.get_visible() and self.mods_row.get_expanded():
            self._mods_expanded()

    def set_resourcepacks(
        self,
        profile: str | None,
        resourcepacks: list[dict],
        on_toggle: Callable[[str], None],
    ) -> None:
        """Render the resource pack list."""
        self.resourcepacks_row.set_visible(True)
        self._pending_resourcepacks = (profile, resourcepacks, on_toggle)
        self.resourcepacks_row.set_subtitle(
            f"{len(resourcepacks)} {i18n.cfg.installed_suffix}"
            if resourcepacks
            else i18n.cfg.no_resourcepacks
        )
        if self.resourcepacks_row.get_expanded():
            self._resourcepacks_expanded()

    def _render(
        self,
        profile: str | None,
        expander: Adw.ExpanderRow,
        rows: list[Adw.ActionRow],
        items: list[dict],
        key: str,
        icon_name: str,
        empty_text: str,
        update_tooltip: str,
        delete_tooltip: str,
        on_toggle: Callable[[str], None],
        on_update: Callable[[str], None],
        on_delete: Callable[[str], None],
    ) -> None:
        """Schedule a content list in small idle batches."""
        signature = tuple(
            (item["filename"], item["enabled"], item.get("project_id"))
            for item in items
        )
        expander.set_subtitle(
            f"{len(items)} {i18n.cfg.installed_suffix}" if items else empty_text
        )
        for row in rows:
            expander.remove(row)
        rows.clear()

        cache_key = (profile or "", key)
        old_source = self._render_sources.pop(cache_key, None)
        if old_source is not None:
            GLib.source_remove(old_source)
        cached = self._render_cache.get(cache_key)
        source = cached[1] if cached and cached[0] == signature else None
        if source is None:
            source_items = items
            new_rows: list[Adw.ActionRow] = []
        else:
            source_items = source
            new_rows = []
        self._render_jobs[cache_key] = {
            "expander": expander,
            "rows": rows,
            "items": source_items,
            "index": 0,
            "cache_key": cache_key,
            "signature": signature,
            "icon_name": icon_name,
            "update_tooltip": update_tooltip,
            "delete_tooltip": delete_tooltip,
            "on_toggle": on_toggle,
            "on_update": on_update,
            "on_delete": on_delete,
            "create": source is None,
            "new_rows": new_rows,
        }
        self._render_sources[cache_key] = GLib.idle_add(
            self._render_batch, cache_key
        )

    def _render_batch(self, cache_key: tuple[str, str]) -> bool:
        """Create or attach one batch of content rows."""
        job = self._render_jobs.get(cache_key)
        if job is None:
            self._render_sources.pop(cache_key, None)
            return False
        batch = config.cfg.layout.render_batch_size
        end = min(job["index"] + batch, len(job["items"]))
        for item in job["items"][job["index"] : end]:
            if job["create"]:
                item_row = self._create_row(
                    item,
                    job["icon_name"],
                    job["update_tooltip"],
                    job["delete_tooltip"],
                    job["on_toggle"],
                    job["on_update"],
                    job["on_delete"],
                )
            else:
                item_row = item
            job["expander"].add_row(item_row)
            job["rows"].append(item_row)
            job["new_rows"].append(item_row)
        job["index"] = end
        if end < len(job["items"]):
            return True
        if job["create"]:
            self._render_cache[cache_key] = (
                job["signature"],
                list(job["rows"]),
            )
        self._render_jobs.pop(cache_key, None)
        self._render_sources.pop(cache_key, None)
        return False

    def _create_row(
        self,
        item: dict,
        icon_name: str,
        update_tooltip: str,
        delete_tooltip: str,
        on_toggle: Callable[[str], None],
        on_update: Callable[[str], None],
        on_delete: Callable[[str], None],
    ) -> Adw.ActionRow:
        """Create one content row with its controls."""
        row = Adw.ActionRow(title=GLib.markup_escape_text(item["title"]))
        image = Gtk.Image.new_from_icon_name(icon_name)
        if item["icon_bytes"]:
            with contextlib.suppress(GLib.Error):
                image.set_from_pixbuf(pixbuf_from_bytes(item["icon_bytes"]))
        row.add_prefix(image)
        switch = Gtk.Switch(active=item["enabled"], valign=Gtk.Align.CENTER)
        switch.connect(
            "state-set",
            lambda _switch, _state, name=item["filename"]: (
                on_toggle(name),
                False,
            )[1],
        )
        suffix = Gtk.Box(
            spacing=config.cfg.layout.row_spacing,
            halign=Gtk.Align.END,
        )
        if item.get("project_id") and on_update:
            update_btn = Gtk.Button(
                icon_name=config.cfg.icons.update_content,
                tooltip_text=update_tooltip,
                valign=Gtk.Align.CENTER,
            )
            update_btn.add_css_class("flat")
            update_btn.connect(
                "clicked",
                lambda _button, name=item["filename"]: on_update(name),
            )
            suffix.append(update_btn)
        delete_btn = Gtk.Button(
            icon_name=config.cfg.icons.remove,
            tooltip_text=delete_tooltip,
            valign=Gtk.Align.CENTER,
        )
        delete_btn.add_css_class("flat")
        delete_btn.connect(
            "clicked",
            lambda _button, name=item["filename"]: on_delete(name),
        )
        suffix.append(delete_btn)
        suffix.append(switch)
        row.add_suffix(suffix)
        return row
