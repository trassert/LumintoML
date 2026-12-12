"""Modrinth search dialogs base and mod browser."""

from __future__ import annotations

from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, GLib, Gtk  # noqa: E402

from modules import config, i18n  # noqa: E402
from modules.utils import pixbuf_from_bytes, run_async  # noqa: E402

if TYPE_CHECKING:
    from collections.abc import Callable

    from modules.data import MinecraftService


class _ModrinthSearchBase(Adw.Window):
    """Base class for Modrinth search dialogs with pagination and debounce."""

    def __init__(
        self, parent: Gtk.Widget, title: str, service: MinecraftService
    ):
        super().__init__(
            transient_for=parent,
            title=title,
            modal=True,
            default_width=520,
            default_height=640,
        )
        self.service = service
        self.modrinth = service.modrinth
        self.offset = 0
        self.query = ""
        self.total_hits = 0
        self._search_timer_id: int | None = None
        self._request = 0

        self.search_entry = Gtk.SearchEntry(
            placeholder_text=i18n.t("search", title=title)
        )
        self.search_entry.connect("search-changed", self._on_search)

        self.list_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.list_box.add_css_class("boxed-list")
        self.scroll = Gtk.ScrolledWindow(child=self.list_box, vexpand=True)
        self.scroll.add_css_class("search-scroll")

        self.prev_btn = Gtk.Button(label=i18n.cfg.previous, sensitive=False)
        self.next_btn = Gtk.Button(label=i18n.cfg.next, sensitive=False)
        self.prev_btn.connect(
            "clicked",
            lambda *_: self._change_page(-config.cfg.modrinth.search_limit),
        )
        self.next_btn.connect(
            "clicked",
            lambda *_: self._change_page(config.cfg.modrinth.search_limit),
        )

        paginator = Gtk.Box(
            spacing=config.cfg.layout.paginator_spacing,
            halign=Gtk.Align.CENTER,
            margin_top=6,
        )
        paginator.append(self.prev_btn)
        paginator.append(self.next_btn)

        self.box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=12,
            margin_top=12,
            margin_bottom=12,
            margin_start=12,
            margin_end=12,
        )
        self.box.append(self.search_entry)
        # Filters should be inserted here by subclasses before scroll
        self.box.append(self.scroll)
        self.box.append(paginator)

        content = Adw.ToolbarView()
        content.add_top_bar(
            Adw.HeaderBar(title_widget=Adw.WindowTitle(title=title))
        )
        content.set_content(self.box)
        self.set_content(content)

    def _on_search(self, entry: Gtk.SearchEntry) -> None:
        self.query = entry.get_text()
        self.offset = 0
        if self._search_timer_id is not None:
            GLib.source_remove(self._search_timer_id)
        self._search_timer_id = GLib.timeout_add(300, self._trigger_search)

    def _trigger_search(self) -> bool:
        self._search_timer_id = None
        self._do_search()
        return False

    def _change_page(self, delta: int) -> None:
        self.offset = max(0, self.offset + delta)
        self._do_search()

    def _do_search(self) -> None:
        self._request += 1
        req = self._request
        run_async(
            lambda o=self.offset: self._fetch(o),
            lambda data, err: (
                self._populate(data) if data and req == self._request else None
            ),
        )

    def _fetch(self, offset: int):
        raise NotImplementedError

    def _populate(self, data: dict) -> None:
        hits = data.get("hits", [])
        self.total_hits = data.get("total_hits", 0)
        self.prev_btn.set_sensitive(self.offset > 0)
        self.next_btn.set_sensitive(
            self.offset + config.cfg.modrinth.search_limit < self.total_hits
        )
        self.list_box.remove_all()
        for hit in hits:
            self._add_hit_row(hit)

    def _add_hit_row(self, hit: dict) -> None:
        raise NotImplementedError

    def _load_icon_async(self, url: str | None, image: Gtk.Image) -> None:
        if not url:
            return
        run_async(
            lambda u=url: pixbuf_from_bytes(self.modrinth.fetch(u)),
            lambda pb, _: image.set_from_pixbuf(pb) if pb else None,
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
        self.profile = profile
        self.loader = loader
        self.version = version
        self.on_installed = on_installed
        self.search_entry.set_placeholder_text(
            i18n.t("search_mods", loader=loader.capitalize(), version=version)
        )
        self._do_search()

    def _fetch(self, offset: int):
        return self.modrinth.search_mods(
            self.query, self.loader, self.version, offset
        )

    def _add_hit_row(self, hit: dict) -> None:
        title = GLib.markup_escape_text(hit.get("title", ""))
        desc = GLib.markup_escape_text(hit.get("description", ""))
        row = Adw.ExpanderRow(title=title, subtitle=desc)

        img = Gtk.Image.new_from_icon_name(config.cfg.icons.mod)
        row.add_prefix(img)
        self._load_icon_async(hit.get("icon_url"), img)

        author = GLib.markup_escape_text(hit.get("author", i18n.cfg.unknown))
        downloads = hit.get("downloads", 0)
        details = Adw.ActionRow(
            title=i18n.t("author", name=author),
            subtitle=i18n.t("downloads", count=f"{downloads:,}"),
        )
        row.add_row(details)

        install_btn = Gtk.Button(
            icon_name=config.cfg.icons.download,
            tooltip_text=i18n.cfg.install_mod,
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
            lambda _, err: (
                (self.on_installed(), self.close()) if not err else None
            ),
        )


class ResourcePackDialog(_ModrinthSearchBase):
    """Resource pack search and install dialog."""

    def __init__(
        self,
        parent: Gtk.Widget,
        profile: str,
        service: MinecraftService,
        on_installed: Callable[[], None],
    ):
        super().__init__(parent, i18n.cfg.browse_resourcepacks, service)
        self.profile = profile
        self.on_installed = on_installed
        self._do_search()

    def _fetch(self, offset: int):
        return self.modrinth.search_resourcepacks(self.query, offset)

    def _add_hit_row(self, hit: dict) -> None:
        title = GLib.markup_escape_text(hit.get("title", ""))
        desc = GLib.markup_escape_text(hit.get("description", ""))
        row = Adw.ExpanderRow(title=title, subtitle=desc)

        img = Gtk.Image.new_from_icon_name(config.cfg.icons.resourcepack)
        row.add_prefix(img)
        self._load_icon_async(hit.get("icon_url"), img)

        author = GLib.markup_escape_text(hit.get("author", i18n.cfg.unknown))
        downloads = hit.get("downloads", 0)
        details = Adw.ActionRow(
            title=i18n.t("author", name=author),
            subtitle=i18n.t("downloads", count=f"{downloads:,}"),
        )
        row.add_row(details)

        install_btn = Gtk.Button(
            icon_name=config.cfg.icons.download,
            tooltip_text=i18n.cfg.install_resourcepack,
            valign=Gtk.Align.CENTER,
        )
        install_btn.add_css_class("flat")
        title = hit.get("title")
        install_btn.connect(
            "clicked",
            lambda _, pid=hit["project_id"], t=title: self._install(pid, t),
        )
        row.add_suffix(install_btn)
        self.list_box.append(row)

    def _install(self, project_id: str, title: str | None = None) -> None:
        run_async(
            lambda: self.service.download_resourcepack(
                self.profile, project_id, title
            ),
            lambda _, err: (
                (self.on_installed(), self.close()) if not err else None
            ),
        )
