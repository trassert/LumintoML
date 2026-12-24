"""Instance page widget for version/loader/mod/resourcepack management."""

from __future__ import annotations

from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Pango", "1.0")

from gi.repository import Adw, GLib, Gtk, Pango  # noqa: E402

from modules import config, i18n  # noqa: E402
from modules.content_row import ContentRow  # noqa: E402
from modules.menu import Menu  # noqa: E402
from modules.responsive import responsive  # noqa: E402
from modules.utils import set_accessible_label  # noqa: E402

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
        on_change_mod_version: Callable[[str], None],
        on_add_resourcepack: Callable,
        on_delete_resourcepack: Callable[[str], None],
        on_update_resourcepack: Callable[[str], None],
        on_check_updates: Callable[[str], None],
        on_update_all: Callable[[str], None],
        on_check_dependencies: Callable,
        on_delete_many: Callable[[str, list[str]], None],
        on_set_enabled_many: Callable[[str, list[str], bool], None],
    ):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        responsive.bind(
            self,
            spacing=config.cfg.layout.content_spacing,
            margin_top=config.cfg.layout.content_margin,
            margin_bottom=config.cfg.layout.content_margin,
            margin_start=config.cfg.layout.content_margin_side,
            margin_end=config.cfg.layout.content_margin_side,
        )
        self.loader = config.cfg.loaders.vanilla
        self.version: str | None = None
        self.install_id: str | None = None
        self._syncing_versions = False
        self.on_loader_changed = on_loader_changed
        self.on_version_changed = on_version_changed
        self.on_add_mod = on_add_mod
        self.on_delete_mod = on_delete_mod
        self.on_update_mod = on_update_mod
        self.on_change_mod_version = on_change_mod_version
        self.on_add_resourcepack = on_add_resourcepack
        self.on_delete_resourcepack = on_delete_resourcepack
        self.on_update_resourcepack = on_update_resourcepack
        self.on_check_updates = on_check_updates
        self.on_update_all = on_update_all
        self.on_check_dependencies = on_check_dependencies
        self.on_delete_many = on_delete_many
        self.on_set_enabled_many = on_set_enabled_many

        mods_section = config.cfg.content.sections.mods
        rp_section = config.cfg.content.sections.resourcepacks
        self._render_cache: dict[
            tuple[str, str], tuple[tuple, list[ContentRow]]
        ] = {}
        self._render_sources: dict[tuple[str, str], int] = {}
        self._render_jobs: dict[tuple[str, str], dict] = {}
        self._content_rows: dict[tuple[str, str], dict[str, ContentRow]] = {}
        self._sections: dict[str, dict] = {}
        self._toolbars: dict[str, dict] = {}
        self._menus: dict[str, Gtk.MenuButton] = {}
        self._selection_mode = {mods_section: False, rp_section: False}
        self._selected: dict[str, set[str]] = {
            mods_section: set(),
            rp_section: set(),
        }
        self._update_available: dict[str, set[str]] = {
            mods_section: set(),
            rp_section: set(),
        }
        self._incompatibilities: dict[str, dict[str, str]] = {
            mods_section: {},
            rp_section: {},
        }
        self._syncing_toolbar = False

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
            "notify::selected", lambda *_: self._version_selected()
        )

        self.state_icon = Gtk.Image.new_from_icon_name(
            config.cfg.icons.download
        )
        self.state_spinner = Adw.Spinner(visible=False)
        responsive.bind(
            self.state_spinner,
            width_request=config.cfg.layout.spinner_size,
            height_request=config.cfg.layout.spinner_size,
        )
        state_prefix = Gtk.Box(valign=Gtk.Align.CENTER)
        state_prefix.append(self.state_spinner)
        state_prefix.append(self.state_icon)
        self.state_label = Gtk.Label(
            xalign=1, ellipsize=Pango.EllipsizeMode.END, label="—"
        )
        self.state_label.add_css_class("dim-label")
        self.state_row = Adw.ActionRow(title=i18n.cfg.status)
        self.state_row.add_prefix(state_prefix)
        self.state_row.add_suffix(self.state_label)

        self.mods_row = Adw.ExpanderRow(title=i18n.cfg.mods, visible=False)
        self.mods_row.set_icon_name(config.cfg.icons.mod)
        self.mods_menu_btn = self._build_menu(mods_section)
        self.mods_row.add_suffix(self.mods_menu_btn)
        self._menus[mods_section] = self.mods_menu_btn
        self.add_mod_btn = Gtk.Button(
            icon_name=config.cfg.icons.add,
            tooltip_text=i18n.cfg.add_mod,
            valign=Gtk.Align.CENTER,
        )
        self.add_mod_btn.add_css_class("flat")
        set_accessible_label(self.add_mod_btn, i18n.cfg.add_mod)
        self.add_mod_btn.connect("clicked", lambda *_: self.on_add_mod())
        self.mods_row.add_suffix(self.add_mod_btn)
        self.mods_row.add_row(self._build_toolbar(mods_section))
        self.mods_row.connect(
            "notify::expanded", lambda *_: self._expanded(mods_section)
        )

        self.resourcepacks_row = Adw.ExpanderRow(
            title=i18n.cfg.resourcepacks, visible=False
        )
        self.resourcepacks_row.set_icon_name(config.cfg.icons.resourcepack)
        self.resourcepacks_menu_btn = self._build_menu(rp_section)
        self.resourcepacks_row.add_suffix(self.resourcepacks_menu_btn)
        self._menus[rp_section] = self.resourcepacks_menu_btn
        self.add_rp_btn = Gtk.Button(
            icon_name=config.cfg.icons.add,
            tooltip_text=i18n.cfg.add_resourcepack,
            valign=Gtk.Align.CENTER,
        )
        self.add_rp_btn.add_css_class("flat")
        set_accessible_label(self.add_rp_btn, i18n.cfg.add_resourcepack)
        self.add_rp_btn.connect(
            "clicked", lambda *_: self.on_add_resourcepack()
        )
        self.resourcepacks_row.add_suffix(self.add_rp_btn)
        self.resourcepacks_row.add_row(self._build_toolbar(rp_section))
        self.resourcepacks_row.connect(
            "notify::expanded", lambda *_: self._expanded(rp_section)
        )

        self._sections[mods_section] = {
            "expander": self.mods_row,
            "rows": [],
            "pending": None,
            "icon_name": config.cfg.icons.mod,
            "update_tooltip": i18n.cfg.update_mod,
            "delete_tooltip": i18n.cfg.delete_mod,
            "on_update": self.on_update_mod,
            "on_delete": self.on_delete_mod,
            "on_change_version": self.on_change_mod_version,
            "change_version_tooltip": i18n.cfg.change_version,
        }
        self._sections[rp_section] = {
            "expander": self.resourcepacks_row,
            "rows": [],
            "pending": None,
            "icon_name": config.cfg.icons.resourcepack,
            "update_tooltip": i18n.cfg.update_resourcepack,
            "delete_tooltip": i18n.cfg.delete_resourcepack,
            "on_update": self.on_update_resourcepack,
            "on_delete": self.on_delete_resourcepack,
            "on_change_version": None,
            "change_version_tooltip": None,
        }

        group = Adw.PreferencesGroup()
        group.add(self.version_row)
        group.add(self.state_row)
        group.add(self.mods_row)
        group.add(self.resourcepacks_row)
        self.append(self.switcher)
        self.append(group)

    def _build_menu(self, section: str) -> Gtk.MenuButton:
        """Build the content actions menu for a section."""
        menu = Menu("content")
        primary = [
            (
                i18n.cfg.check_updates,
                lambda: self.on_check_updates(section),
            ),
            (i18n.cfg.update_all, lambda: self.on_update_all(section)),
        ]
        if section == config.cfg.content.sections.mods:
            primary.append(
                (
                    i18n.cfg.check_dependencies,
                    lambda: self.on_check_dependencies(),
                )
            )
        primary.append(
            (i18n.cfg.select_items, lambda: self.select_mode(section))
        )
        menu.add_section(primary)
        button = menu.button(config.cfg.icons.menu, i18n.cfg.content_actions)
        button.set_sensitive(True)
        return button

    def _build_toolbar(self, section: str) -> Adw.ActionRow:
        """Build the bulk selection toolbar row of a section."""
        row = Adw.ActionRow(
            title=i18n.t("selected_count", count=0), visible=False
        )
        select_all = Gtk.ToggleButton(
            icon_name=config.cfg.icons.select_all,
            tooltip_text=i18n.cfg.select_all,
            valign=Gtk.Align.CENTER,
        )
        select_all.add_css_class("flat")
        set_accessible_label(select_all, i18n.cfg.select_all)
        select_all.connect(
            "toggled",
            lambda button: self._on_select_all(section, button.get_active()),
        )
        menu = Menu("bulk")
        menu.add_section(
            [
                (
                    i18n.cfg.enable_selected,
                    lambda: self._bulk_enabled(section, True),
                ),
                (
                    i18n.cfg.disable_selected,
                    lambda: self._bulk_enabled(section, False),
                ),
            ]
        )
        menu.add_section(
            [
                (
                    i18n.cfg.delete_selected,
                    lambda: self._bulk_delete(section),
                    True,
                )
            ]
        )
        actions_btn = menu.button(
            config.cfg.icons.menu, i18n.cfg.selected_actions
        )
        cancel_btn = Gtk.Button(
            icon_name=config.cfg.icons.close,
            tooltip_text=i18n.cfg.cancel,
            valign=Gtk.Align.CENTER,
        )
        cancel_btn.add_css_class("flat")
        set_accessible_label(cancel_btn, i18n.cfg.cancel)
        cancel_btn.connect("clicked", lambda *_: self.exit_selection(section))
        suffix = Gtk.Box(
            spacing=config.cfg.layout.row_spacing,
            halign=Gtk.Align.END,
        )
        for widget in (select_all, actions_btn, cancel_btn):
            suffix.append(widget)
        row.add_suffix(suffix)
        self._toolbars[section] = {
            "row": row,
            "select_all": select_all,
            "actions": actions_btn,
            "cancel": cancel_btn,
        }
        return row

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
        mods_section = config.cfg.content.sections.mods
        rp_section = config.cfg.content.sections.resourcepacks
        self._menus[mods_section].set_tooltip_text(i18n.cfg.content_actions)
        self._menus[rp_section].set_tooltip_text(i18n.cfg.content_actions)
        self._sections[mods_section]["update_tooltip"] = i18n.cfg.update_mod
        self._sections[mods_section]["delete_tooltip"] = i18n.cfg.delete_mod
        self._sections[mods_section]["change_version_tooltip"] = (
            i18n.cfg.change_version
        )
        self._sections[rp_section]["update_tooltip"] = (
            i18n.cfg.update_resourcepack
        )
        self._sections[rp_section]["delete_tooltip"] = (
            i18n.cfg.delete_resourcepack
        )
        for section in self._sections:
            toolbar = self._toolbars[section]
            toolbar["select_all"].set_tooltip_text(i18n.cfg.select_all)
            set_accessible_label(toolbar["select_all"], i18n.cfg.select_all)
            toolbar["actions"].set_tooltip_text(i18n.cfg.selected_actions)
            set_accessible_label(toolbar["actions"], i18n.cfg.selected_actions)
            toolbar["cancel"].set_tooltip_text(i18n.cfg.cancel)
            set_accessible_label(toolbar["cancel"], i18n.cfg.cancel)
            self._sync_toolbar(section)
            self._apply_section_rows(section)

    def _on_loader_changed(self) -> None:
        """React to a loader selection."""
        self.loader = (
            self.switcher.get_active_name() or config.cfg.loaders.vanilla
        )
        self.on_loader_changed()

    def _version_selected(self) -> None:
        """Forward user version selections to the window."""
        if not self._syncing_versions:
            self.on_version_changed()

    def _select_index(
        self,
        versions: list[str],
        preferred: str | None,
        installed_ids: set[str] | None,
    ) -> int:
        """Pick a version index preferring saved, then installed choices."""
        if preferred and preferred in versions:
            return versions.index(preferred)
        if installed_ids:
            for index, version in enumerate(versions):
                if version in installed_ids:
                    return index
        return 0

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
        self._syncing_versions = True
        self.version_row.set_model(Gtk.StringList.new(versions))
        self.version_row.set_sensitive(bool(versions))
        if versions:
            self.version_row.set_selected(
                self._select_index(versions, preferred, installed_ids)
            )
        self._syncing_versions = False

    def select_version(
        self,
        preferred: str | None,
        installed_ids: set[str] | None = None,
    ) -> None:
        """Select the saved version without rebuilding the model."""
        model = self.version_row.get_model()
        if not model or model.get_n_items() == 0:
            return
        versions = [
            model.get_string(index) for index in range(model.get_n_items())
        ]
        self._syncing_versions = True
        self.version_row.set_selected(
            self._select_index(versions, preferred, installed_ids)
        )
        self._syncing_versions = False

    def set_state(
        self,
        version: str | None,
        install_id: str | None,
        installed: bool,
        loading: bool,
        loader_version: str | None = None,
    ) -> None:
        """Update the version status row."""
        self.version, self.install_id = version, install_id
        self.state_spinner.set_visible(loading)
        self.state_icon.set_visible(not loading)
        if loading:
            text, icon = i18n.cfg.loading_versions, config.cfg.icons.download
        elif not version:
            text, icon = (
                i18n.cfg.no_version_available,
                config.cfg.icons.download,
            )
        elif installed:
            text, icon = i18n.cfg.ready_to_play, config.cfg.icons.check
        else:
            text, icon = i18n.cfg.not_installed, config.cfg.icons.download
        if (
            version
            and loader_version
            and not loading
            and self.loader != config.cfg.loaders.vanilla
        ):
            text = i18n.t(
                "status_with_loader",
                state=text,
                loader=self._loader_title(self.loader),
                loader_version=loader_version,
            )

        if self.state_label.get_text() != text:
            self.state_label.set_text(text)
        self.state_icon.set_from_icon_name(icon)
        self.state_label.remove_css_class("success")
        if installed and not loading:
            self.state_label.add_css_class("success")

    def _loader_title(self, loader_id: str) -> str:
        """Return the display title of a loader."""
        for item in config.cfg.loaders.list:
            if item[0] == loader_id:
                return item[1]
        return loader_id

    def set_update_available(self, section: str, filenames: set[str]) -> None:
        """Store and highlight files that have available updates."""
        self._update_available[section] = {
            self._base(name) for name in filenames
        }
        self._apply_section_rows(section)

    def clear_update(self, section: str, filename: str) -> None:
        """Remove the update highlight from one file."""
        self._update_available[section].discard(self._base(filename))
        self._apply_section_rows(section)

    def _base(self, filename: str) -> str:
        """Return a filename without its disabled suffix."""
        return filename.removesuffix(config.cfg.files.disabled_ext)

    def select_mode(self, section: str) -> None:
        """Enter bulk selection mode for a content section."""
        for other in self._sections:
            if other != section and self._selection_mode[other]:
                self.exit_selection(other)
        self._selection_mode[section] = True
        self._selected[section].clear()
        self._toolbars[section]["row"].set_visible(True)
        self._sync_toolbar(section)
        self._sections[section]["expander"].set_expanded(True)
        self._apply_section_rows(section)

    def exit_selection(self, section: str) -> None:
        """Leave bulk selection mode for a content section."""
        self._selection_mode[section] = False
        self._selected[section].clear()
        self._toolbars[section]["row"].set_visible(False)
        self._apply_section_rows(section)

    def _on_row_selected(
        self, section: str, filename: str, active: bool
    ) -> None:
        """Update the selection set of a section."""
        if not self._selection_mode.get(section):
            return
        if active:
            self._selected[section].add(filename)
        else:
            self._selected[section].discard(filename)
        self._sync_toolbar(section)

    def _sync_toolbar(self, section: str) -> None:
        """Update selection toolbar labels and button availability."""
        toolbar = self._toolbars[section]
        pending = self._sections[section]["pending"]
        items = pending[1] if pending else []
        selected = self._selected[section]
        all_selected = bool(items) and all(
            item["filename"] in selected for item in items
        )
        toolbar["row"].set_title(i18n.t("selected_count", count=len(selected)))
        self._syncing_toolbar = True
        toolbar["select_all"].set_active(all_selected)
        toolbar["select_all"].set_sensitive(bool(items))
        self._syncing_toolbar = False
        toolbar["actions"].set_sensitive(bool(selected))

    def _on_select_all(self, section: str, active: bool) -> None:
        """Select or deselect all items of a section."""
        if self._syncing_toolbar:
            return
        pending = self._sections[section]["pending"]
        items = pending[1] if pending else []
        if active:
            self._selected[section] = {item["filename"] for item in items}
        else:
            self._selected[section].clear()
        self._apply_section_rows(section)
        self._sync_toolbar(section)

    def _bulk_enabled(self, section: str, enabled: bool) -> None:
        """Enable or disable all selected items."""
        filenames = list(self._selected[section])
        if not filenames:
            return
        self.exit_selection(section)
        self.on_set_enabled_many(section, filenames, enabled)

    def _bulk_delete(self, section: str) -> None:
        """Delete all selected items."""
        filenames = list(self._selected[section])
        if not filenames:
            return
        self.exit_selection(section)
        self.on_delete_many(section, filenames)

    def set_incompatibilities(
        self, section: str, incompatibilities: dict[str, str]
    ) -> None:
        """Update compatibility warnings for one content section."""
        self._incompatibilities[section] = incompatibilities
        self._apply_section_rows(section)

    def collapse_content(self) -> None:
        """Collapse content lists before switching profiles."""
        for source in self._render_sources.values():
            GLib.source_remove(source)
        self._render_sources.clear()
        self._content_rows.clear()
        for section in self._sections:
            self._selection_mode[section] = False
            self._selected[section].clear()
            self._update_available[section].clear()
            self._incompatibilities[section].clear()
            self._toolbars[section]["row"].set_visible(False)
        self.mods_row.set_expanded(False)
        self.resourcepacks_row.set_expanded(False)

    def _expanded(self, section: str) -> None:
        """Render pending content when its expander is opened."""
        state = self._sections[section]
        if state["expander"].get_expanded() and state["pending"]:
            profile, items, on_toggle = state["pending"]
            self._render(profile, section, items, on_toggle)

    def set_mods(
        self,
        profile: str | None,
        mods: list[dict],
        on_toggle: Callable[[str], None],
    ) -> None:
        """Render the mod list."""
        self.mods_row.set_visible(self.loader != config.cfg.loaders.vanilla)
        self._set_content(
            config.cfg.content.sections.mods,
            profile,
            mods,
            on_toggle,
            i18n.cfg.no_mods,
        )

    def set_resourcepacks(
        self,
        profile: str | None,
        resourcepacks: list[dict],
        on_toggle: Callable[[str], None],
    ) -> None:
        """Render the resource pack list."""
        self.resourcepacks_row.set_visible(True)
        self._set_content(
            config.cfg.content.sections.resourcepacks,
            profile,
            resourcepacks,
            on_toggle,
            i18n.cfg.no_resourcepacks,
        )

    def _set_content(
        self,
        section: str,
        profile: str | None,
        items: list[dict],
        on_toggle: Callable[[str], None],
        empty_text: str,
    ) -> None:
        """Store pending content and refresh its expander."""
        state = self._sections[section]
        state["pending"] = (profile, items, on_toggle)
        valid = {item["filename"] for item in items}
        self._selected[section] &= valid
        bases = {self._base(name) for name in valid}
        self._update_available[section] &= bases
        state["expander"].set_subtitle(
            f"{len(items)} {i18n.cfg.installed_suffix}" if items else empty_text
        )
        state["expander"].set_enable_expansion(bool(items))
        if not items:
            state["expander"].set_expanded(False)
        if self._selection_mode[section]:
            self._sync_toolbar(section)
        if state["expander"].get_visible() and state["expander"].get_expanded():
            self._expanded(section)

    def _render(
        self,
        profile: str | None,
        section: str,
        items: list[dict],
        on_toggle: Callable[[str], None],
    ) -> None:
        """Schedule a content list in small idle batches."""
        state = self._sections[section]
        expander = state["expander"]
        rows = state["rows"]
        signature = tuple(
            (
                item["filename"],
                item["enabled"],
                item.get("project_id"),
                item.get("version_id"),
            )
            for item in items
        )
        for content_row in rows:
            expander.remove(content_row.row)
        rows.clear()

        cache_key = (profile or "", section)
        self._content_rows[cache_key] = {}
        old_source = self._render_sources.pop(cache_key, None)
        if old_source is not None:
            GLib.source_remove(old_source)
        cached = self._render_cache.get(cache_key)
        source = cached[1] if cached and cached[0] == signature else None
        if source is None:
            source_items = items
            new_rows: list[ContentRow] = []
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
            "section": section,
            "icon_name": state["icon_name"],
            "update_tooltip": state["update_tooltip"],
            "delete_tooltip": state["delete_tooltip"],
            "on_toggle": on_toggle,
            "on_update": state["on_update"],
            "on_delete": state["on_delete"],
            "on_change_version": state.get("on_change_version"),
            "change_version_tooltip": state.get("change_version_tooltip"),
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
                    job["section"],
                    job["icon_name"],
                    job["update_tooltip"],
                    job["delete_tooltip"],
                    job["on_toggle"],
                    job["on_update"],
                    job["on_delete"],
                    job["on_change_version"],
                    job["change_version_tooltip"],
                )
            else:
                item_row = item
            self._apply_row_state(cache_key, item_row)
            job["expander"].add_row(item_row.row)
            job["rows"].append(item_row)
            self._content_rows.setdefault(cache_key, {})[item_row.filename] = (
                item_row
            )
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

    def _apply_row_state(
        self, cache_key: tuple[str, str], content_row: ContentRow
    ) -> None:
        """Apply selection mode, selection and update highlight to a row."""
        section = cache_key[1]
        content_row.set_selected(
            content_row.filename in self._selected.get(section, set())
        )
        content_row.set_select_mode(self._selection_mode.get(section, False))
        content_row.set_update_available(
            self._base(content_row.filename)
            in self._update_available.get(section, set())
        )
        supported = self._incompatibilities.get(section, {}).get(
            content_row.filename
        )
        tooltip = (
            i18n.t(
                "incompatible_version",
                supported=supported,
                current=self.version,
            )
            if supported and self.version
            else None
        )
        content_row.set_compatibility(supported, tooltip)

    def _apply_section_rows(self, section: str) -> None:
        """Re-apply visual state to rendered rows of a section."""
        pending = self._sections[section]["pending"]
        if not pending:
            return
        cache_key = (pending[0] or "", section)
        for content_row in self._content_rows.get(cache_key, {}).values():
            self._apply_row_state(cache_key, content_row)

    def _create_row(
        self,
        item: dict,
        section: str,
        icon_name: str,
        update_tooltip: str,
        delete_tooltip: str,
        on_toggle: Callable[[str], None],
        on_update: Callable[[str], None],
        on_delete: Callable[[str], None],
        on_change_version: Callable[[str], None] | None,
        change_version_tooltip: str | None,
    ) -> ContentRow:
        """Create one content row with its controls."""
        return ContentRow(
            item,
            icon_name,
            update_tooltip,
            delete_tooltip,
            on_toggle,
            on_update,
            on_delete,
            lambda filename, active: self._on_row_selected(
                section, filename, active
            ),
            on_change_version,
            change_version_tooltip,
        )
