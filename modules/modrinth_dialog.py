"""Modrinth search dialogs base, mod browser and resource pack browser."""

from __future__ import annotations

from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, GLib, Gtk  # noqa: E402

from modules import config, i18n  # noqa: E402
from modules.responsive import responsive  # noqa: E402
from modules.utils import (  # noqa: E402
    pixbuf_from_bytes,
    run_async,
    set_accessible_label,
)
from modules.version_dialog import VersionDialog  # noqa: E402

if TYPE_CHECKING:
    from collections.abc import Callable

    from modules.minecraft_service import MinecraftService


class _ModrinthSearchBase(Adw.Window):
    """Base class for Modrinth search dialogs with pagination and debounce."""

    icon_name = config.cfg.icons.mod

    def __init__(
        self, parent: Gtk.Widget, title: str, service: MinecraftService
    ):
        super().__init__(
            transient_for=parent,
            title=title,
            modal=True,
            default_width=config.cfg.layout.search_width,
            default_height=config.cfg.layout.search_height,
        )
        responsive.bind(
            self,
            default_width=config.cfg.layout.search_width,
            default_height=config.cfg.layout.search_height,
        )
        self.service = service
        self.modrinth = service.modrinth
        self.offset = 0
        self.query = ""
        self.total_hits = 0
        self._search_timer_id: int | None = None
        self._request = 0
        self._append = False
        self.install_action_label = ""

        self.search_entry = Gtk.SearchEntry(
            placeholder_text=i18n.t("search", title=title)
        )
        set_accessible_label(self.search_entry, i18n.t("search", title=title))
        self.search_entry.connect("search-changed", self._on_search)

        self.status_label = Gtk.Label(xalign=0, wrap=True, visible=False)
        self.status_label.add_css_class("dim-label")

        self.list_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.list_box.add_css_class("boxed-list")
        self.scroll = Gtk.ScrolledWindow(child=self.list_box, vexpand=True)
        self.scroll.add_css_class("search-scroll")

        self.load_more = Gtk.Button(
            label=i18n.cfg.load_more,
            halign=Gtk.Align.CENTER,
            visible=False,
        )
        self.load_more.add_css_class("pill")
        self.load_more.connect("clicked", lambda *_: self._do_search(True))

        self.box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=config.cfg.layout.group_spacing,
            margin_top=config.cfg.layout.group_spacing,
            margin_bottom=config.cfg.layout.group_spacing,
            margin_start=config.cfg.layout.group_spacing,
            margin_end=config.cfg.layout.group_spacing,
        )
        self.box.append(self.search_entry)
        self.box.append(self.status_label)
        self.box.append(self.scroll)
        self.box.append(self.load_more)

        content = Adw.ToolbarView()
        content.add_top_bar(
            Adw.HeaderBar(title_widget=Adw.WindowTitle(title=title))
        )
        content.set_content(self.box)
        self.set_content(content)

    def _on_search(self, entry: Gtk.SearchEntry) -> None:
        """Debounce search entry changes."""
        self.query = entry.get_text()
        self.offset = 0
        if self._search_timer_id is not None:
            GLib.source_remove(self._search_timer_id)
        self._search_timer_id = GLib.timeout_add(
            config.cfg.layout.search_debounce, self._trigger_search
        )

    def _trigger_search(self) -> bool:
        """Run a debounced search once."""
        self._search_timer_id = None
        self._do_search()
        return False

    def _set_status(self, text: str | None) -> None:
        """Show or hide a search status message."""
        self.status_label.set_text(text or "")
        self.status_label.set_visible(bool(text))

    def _do_search(self, append: bool = False) -> None:
        """Start an asynchronous search and ignore stale responses."""
        self._request += 1
        request_id = self._request
        self._append = append
        self.load_more.set_sensitive(False)
        self._set_status(None)
        run_async(
            lambda: self._fetch(self.offset),
            lambda data, error: self._search_done(request_id, data, error),
        )

    def _search_done(
        self,
        request_id: int,
        data: dict | None,
        error: Exception | None,
    ) -> None:
        """Apply a search response unless it is stale."""
        if request_id != self._request:
            return
        if error:
            self._set_status(i18n.t("search_failed", error=error))
            self.load_more.set_sensitive(True)
            return
        self._populate(data or {})

    def _fetch(self, offset: int) -> dict:
        """Fetch one page of search results."""
        raise NotImplementedError

    def _populate(self, data: dict) -> None:
        """Render a page of search results or append the next page."""
        hits = data.get("hits", [])
        self.total_hits = data.get("total_hits", 0)
        self._set_status(None)
        if not self._append:
            self.list_box.remove_all()
            self.offset = 0
        for hit in hits:
            self._add_hit_row(hit)
        self.offset += len(hits)
        self.load_more.set_sensitive(True)
        self.load_more.set_visible(bool(hits) and self.offset < self.total_hits)

    def _add_hit_row(self, hit: dict) -> None:
        """Add a generic project row with metadata and install action."""
        title = GLib.markup_escape_text(hit.get("title", ""))
        description = hit.get("description", "")
        row = Adw.ActionRow(
            title=title, subtitle=GLib.markup_escape_text(description)
        )
        row.set_tooltip_text(description)

        image = Gtk.Image.new_from_icon_name(self.icon_name)
        responsive.bind(image, pixel_size=config.cfg.layout.icon_size)
        row.add_prefix(image)
        self._load_icon_async(hit.get("icon_url"), image)

        author = GLib.markup_escape_text(hit.get("author", i18n.cfg.unknown))
        downloads = hit.get("downloads", 0)
        meta = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            valign=Gtk.Align.CENTER,
            spacing=config.cfg.layout.popover_spacing,
        )
        for text in (
            i18n.t("author", name=author),
            i18n.t("downloads", count=f"{downloads:,}"),
        ):
            label = Gtk.Label(label=text, xalign=1)
            label.add_css_class("dim-label")
            label.add_css_class("caption")
            meta.append(label)

        install_btn = Gtk.Button(
            label=self.install_action_label,
            icon_name=config.cfg.icons.download,
            tooltip_text=self.install_action_label,
            valign=Gtk.Align.CENTER,
        )
        install_btn.add_css_class("flat")
        set_accessible_label(install_btn, self.install_action_label)
        install_btn.connect(
            "clicked", lambda _button, item=hit: self._on_install(item)
        )
        suffix = Gtk.Box(
            spacing=config.cfg.layout.row_spacing, valign=Gtk.Align.CENTER
        )
        suffix.append(meta)
        suffix.append(install_btn)
        row.add_suffix(suffix)
        self.list_box.append(row)

    def _on_install(self, hit: dict) -> None:
        """Install a selected project."""
        raise NotImplementedError

    def _installed(self, _result, error: Exception | None) -> None:
        """Report an install result and close on success."""
        if error:
            self._set_status(i18n.t("installation_failed", error=error))
            return
        self.on_installed()
        self.close()

    def _load_icon_async(self, url: str | None, image: Gtk.Image) -> None:
        """Load a remote project icon into an image widget."""
        if not url:
            return
        run_async(
            lambda link=url: pixbuf_from_bytes(self.modrinth.fetch_icon(link)),
            lambda pixbuf, _error: (
                image.set_from_pixbuf(pixbuf) if pixbuf else None
            ),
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
        super().__init__(parent, i18n.cfg.browse_mods, service)
        self.install_action_label = i18n.cfg.install_mod
        self.profile = profile
        self.loader = loader
        self.version = version
        self.on_installed = on_installed
        self.search_entry.set_placeholder_text(
            i18n.t("search_mods", loader=loader.capitalize(), version=version)
        )
        self._do_search()

    def _fetch(self, offset: int) -> dict:
        """Fetch matching mods."""
        return self.modrinth.search(
            config.cfg.modrinth.project_types.mod,
            self.query,
            offset,
            self.loader,
            self.version,
        )

    def _on_install(self, hit: dict) -> None:
        """Open the version picker and install the chosen mod version."""
        project_id = hit["project_id"]

        def apply(version_data: dict, progress: Callable) -> str | None:
            return self.service.content.install_mod_version(
                self.profile, project_id, version_data, progress
            ).name

        VersionDialog(
            self,
            hit.get("title", ""),
            lambda: self.modrinth.versions(
                project_id, self.loader, self.version
            ),
            apply,
            None,
            self._installed,
        ).present()


class ResourcePackDialog(_ModrinthSearchBase):
    """Resource pack search and install dialog."""

    icon_name = config.cfg.icons.resourcepack

    def __init__(
        self,
        parent: Gtk.Widget,
        profile: str,
        service: MinecraftService,
        on_installed: Callable[[], None],
    ):
        super().__init__(parent, i18n.cfg.browse_resourcepacks, service)
        self.install_action_label = i18n.cfg.install_resourcepack
        self.profile = profile
        self.on_installed = on_installed
        self._do_search()

    def _fetch(self, offset: int) -> dict:
        """Fetch matching resource packs."""
        return self.modrinth.search(
            config.cfg.modrinth.project_types.resourcepack,
            self.query,
            offset,
        )

    def _on_install(self, hit: dict) -> None:
        """Download and install a resource pack."""
        run_async(
            lambda: self.service.content.download_resourcepack(
                self.profile, hit["project_id"], hit.get("title")
            ),
            self._installed,
        )
