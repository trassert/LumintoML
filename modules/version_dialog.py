"""Modal dialog to pick and install a specific mod version."""

from __future__ import annotations

from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, GLib, Gtk  # noqa: E402

from modules import config, i18n  # noqa: E402
from modules.responsive import responsive  # noqa: E402
from modules.utils import run_async, set_accessible_label  # noqa: E402

if TYPE_CHECKING:
    from collections.abc import Callable


class VersionDialog(Adw.Window):
    """List Modrinth versions and download the selected one with progress."""

    def __init__(
        self,
        parent: Gtk.Window,
        title: str,
        fetch: Callable[[], list[dict]],
        apply: Callable[[dict, Callable[[int, int], None]], str | None],
        current_version_id: str | None,
        on_finished: Callable[[str | None, Exception | None], None],
    ):
        self.fetch = fetch
        self.apply = apply
        self.current_version_id = current_version_id
        self.on_finished = on_finished
        self.versions: list[dict] = []
        self._closed = False
        super().__init__(
            transient_for=parent,
            title=i18n.cfg.versions_title,
            modal=True,
            default_width=config.cfg.layout.update_width,
            default_height=config.cfg.layout.update_height,
        )
        responsive.bind(
            self,
            default_width=config.cfg.layout.update_width,
            default_height=config.cfg.layout.update_height,
        )
        self.connect("close-request", self._on_close)

        self.spinner = Adw.Spinner()
        responsive.bind(
            self.spinner,
            width_request=config.cfg.layout.spinner_size,
            height_request=config.cfg.layout.spinner_size,
        )
        self.status_label = Gtk.Label(
            label=i18n.cfg.loading_versions_list,
            xalign=0,
            wrap=True,
            hexpand=True,
        )
        self.progress_bar = Gtk.ProgressBar(hexpand=True)
        status_row = Gtk.Box(
            spacing=config.cfg.layout.row_spacing,
            valign=Gtk.Align.CENTER,
        )
        status_row.append(self.spinner)
        status_row.append(self.status_label)
        self.progress_box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=config.cfg.layout.popover_spacing,
        )
        self.progress_box.append(status_row)
        self.progress_box.append(self.progress_bar)

        self.heading = Gtk.Label(
            label=GLib.markup_escape_text(title),
            xalign=0,
            wrap=True,
            visible=False,
        )
        self.heading.add_css_class("heading")
        self.list_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.list_box.add_css_class("boxed-list")
        self.scroll = Gtk.ScrolledWindow(
            child=self.list_box, vexpand=True, visible=False
        )
        self.scroll.add_css_class("search-scroll")

        self.close_btn = Gtk.Button(label=i18n.cfg.close)
        self.close_btn.connect("clicked", lambda *_: self.close())
        self.latest_btn = Gtk.Button(
            label=i18n.cfg.install_latest, visible=False
        )
        self.latest_btn.add_css_class("suggested-action")
        self.latest_btn.connect("clicked", lambda *_: self._install_latest())
        buttons = Gtk.Box(
            spacing=config.cfg.layout.row_spacing,
            halign=Gtk.Align.END,
        )
        buttons.append(self.close_btn)
        buttons.append(self.latest_btn)

        main = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=config.cfg.layout.group_spacing,
            margin_top=config.cfg.layout.group_spacing,
            margin_bottom=config.cfg.layout.group_spacing,
            margin_start=config.cfg.layout.group_spacing,
            margin_end=config.cfg.layout.group_spacing,
        )
        main.append(self.progress_box)
        main.append(self.heading)
        main.append(self.scroll)
        main.append(buttons)

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(
            Adw.HeaderBar(
                title_widget=Adw.WindowTitle(title=i18n.cfg.versions_title)
            )
        )
        toolbar.set_content(main)
        self.set_content(toolbar)
        self._start_load()

    def _on_close(self, *_args) -> bool:
        """Remember that the dialog was closed."""
        self._closed = True
        return False

    def _set_progress(self, label: str, done: int, total: int) -> None:
        """Update the download progress indicator."""
        if self._closed:
            return
        fraction = done / total if total else 0.0
        if total:
            label = f"{label} {int(fraction * 100)}%"
        self.status_label.set_text(label)
        self.progress_bar.set_fraction(fraction)

    def _start_load(self) -> None:
        """Load available versions asynchronously."""
        run_async(self.fetch, self._loaded)

    def _loaded(
        self, versions: list[dict] | None, error: Exception | None
    ) -> None:
        """Populate the version list or show an error."""
        if self._closed:
            return
        self.spinner.set_visible(False)
        self.progress_bar.set_visible(False)
        if error:
            self.status_label.set_text(
                i18n.t("versions_load_failed", error=error)
            )
            return
        versions = versions or []
        self.versions = versions
        if not versions:
            self.status_label.set_text(i18n.cfg.no_versions)
            return
        self.progress_box.set_visible(False)
        for version in versions:
            self._add_row(version)
        self.latest_btn.set_sensitive(
            versions[0].get("id") != self.current_version_id
        )
        self.latest_btn.set_visible(True)
        self.heading.set_visible(True)
        self.scroll.set_visible(True)

    def _install_latest(self) -> None:
        """Install the newest compatible version."""
        if self.versions:
            self._install(self.versions[0])

    def _add_row(self, version: dict) -> None:
        """Add one selectable version row with an install action."""
        number = version.get("version_number", version.get("id", ""))
        subtitle_parts = version.get("game_versions") or []
        subtitle = ", ".join(subtitle_parts)
        is_current = version.get("id") == self.current_version_id
        if is_current:
            subtitle = (
                f"{i18n.cfg.current_version} · {subtitle}"
                if subtitle
                else i18n.cfg.current_version
            )
        row = Adw.ActionRow(
            title=GLib.markup_escape_text(str(number)),
            subtitle=GLib.markup_escape_text(subtitle),
        )
        if is_current:
            row.add_prefix(Gtk.Image.new_from_icon_name(config.cfg.icons.check))
        else:
            install_btn = Gtk.Button(
                label=i18n.cfg.install_mod,
                icon_name=config.cfg.icons.download,
                tooltip_text=i18n.cfg.install_mod,
                valign=Gtk.Align.CENTER,
            )
            install_btn.add_css_class("flat")
            set_accessible_label(install_btn, i18n.cfg.install_mod)
            install_btn.connect(
                "clicked", lambda _button, data=version: self._install(data)
            )
            row.add_suffix(install_btn)
        self.list_box.append(row)

    def _install(self, version_data: dict) -> None:
        """Download the selected version with progress."""
        self.heading.set_visible(False)
        self.scroll.set_visible(False)
        self.latest_btn.set_visible(False)
        self.close_btn.set_sensitive(False)
        self.progress_box.set_visible(True)
        self.spinner.set_visible(True)
        self.progress_bar.set_visible(True)
        label = i18n.cfg.downloading_mod
        self._set_progress(label, 0, 0)

        def report(done: int, total: int) -> None:
            GLib.idle_add(self._set_progress, label, done, total)

        run_async(lambda: self.apply(version_data, report), self._installed)

    def _installed(self, result: str | None, error: Exception | None) -> None:
        """Report the install result and close the dialog."""
        if self._closed:
            return
        self.on_finished(result, error)
        self.close()
