"""Modal dialog that checks and applies content updates."""

from __future__ import annotations

from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, GLib, Gtk  # noqa: E402

from modules import config, i18n  # noqa: E402
from modules.responsive import responsive  # noqa: E402
from modules.utils import run_async  # noqa: E402

if TYPE_CHECKING:
    from collections.abc import Callable

    from modules.minecraft_service import MinecraftService


class UpdateDialog(Adw.Window):
    """Check available updates, confirm them and show progress."""

    def __init__(
        self,
        parent: Gtk.Window,
        service: MinecraftService,
        profile: str,
        section: str,
        loader: str | None,
        game_version: str | None,
        on_checked: Callable[[str, set[str]], None],
        on_finished: Callable[[int, Exception | None], None],
        apply_updates: bool = True,
    ):
        self.apply_updates = apply_updates
        self.service = service
        self.profile = profile
        self.section = section
        self.loader = loader
        self.game_version = game_version
        self.on_checked = on_checked
        self.on_finished = on_finished
        self.entries: list[dict] = []
        self._closed = False
        is_mods = section == config.cfg.content.sections.mods
        title = (
            i18n.cfg.updates_title_mods
            if is_mods
            else i18n.cfg.updates_title_resourcepacks
        )
        super().__init__(
            transient_for=parent,
            title=title,
            modal=True,
            default_width=config.cfg.layout.update_width,
            default_height=config.cfg.layout.update_height,
        )
        responsive.style(self)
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
            label=i18n.cfg.checking_updates,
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

        if self.apply_updates:
            heading = (
                i18n.cfg.updates_heading_mods
                if is_mods
                else i18n.cfg.updates_heading_resourcepacks
            )
        else:
            heading = (
                i18n.cfg.available_updates_heading_mods
                if is_mods
                else i18n.cfg.available_updates_heading_resourcepacks
            )
        self.heading = Gtk.Label(
            label=heading, xalign=0, wrap=True, visible=False
        )
        self.heading.add_css_class("heading")
        self.list_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.list_box.add_css_class("boxed-list")
        self.scroll = Gtk.ScrolledWindow(
            child=self.list_box, vexpand=True, visible=False
        )
        self.scroll.add_css_class("search-scroll")

        self.cancel_btn = Gtk.Button(
            label=i18n.cfg.cancel if self.apply_updates else i18n.cfg.close
        )
        self.cancel_btn.connect("clicked", lambda *_: self.close())
        self.continue_btn = Gtk.Button(
            label=i18n.cfg.continue_update, visible=False
        )
        self.continue_btn.add_css_class("suggested-action")
        self.continue_btn.connect("clicked", lambda *_: self._start_update())
        buttons = Gtk.Box(
            spacing=config.cfg.layout.row_spacing,
            halign=Gtk.Align.END,
        )
        buttons.append(self.cancel_btn)
        buttons.append(self.continue_btn)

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
            Adw.HeaderBar(title_widget=Adw.WindowTitle(title=title))
        )
        toolbar.set_content(main)
        self.set_content(toolbar)
        self._start_check()

    def _on_close(self, *_args) -> bool:
        """Remember that the dialog was closed."""
        self._closed = True
        return False

    def _set_progress(self, label: str, current: int, total: int) -> None:
        """Update the dialog progress indicator."""
        if self._closed:
            return
        self.spinner.set_visible(True)
        self.progress_bar.set_visible(True)
        text = f"{label} {current}/{total}" if total else label
        self.status_label.set_text(text)
        self.progress_bar.set_fraction(current / total if total else 0.0)

    def _start_check(self) -> None:
        """Start checking available updates asynchronously."""
        label = i18n.cfg.checking_updates
        self._set_progress(label, 0, 0)

        def report(current: int, total: int) -> None:
            GLib.idle_add(self._set_progress, label, current, total)

        run_async(
            lambda: self.service.content.updates(
                self.profile,
                self.section,
                self.loader,
                self.game_version,
                report,
            ),
            self._checked,
        )

    def _checked(
        self, entries: list[dict] | None, error: Exception | None
    ) -> None:
        """Show the confirmed update list or an error."""
        if self._closed:
            return
        if error:
            self.spinner.set_visible(False)
            self.progress_bar.set_visible(False)
            self.status_label.set_text(i18n.t("check_failed", error=error))
            self.cancel_btn.set_label(i18n.cfg.close)
            return
        entries = entries or []
        self.on_checked(self.section, {entry["base"] for entry in entries})
        if not entries:
            self.spinner.set_visible(False)
            self.progress_bar.set_visible(False)
            self.status_label.set_text(i18n.cfg.no_updates)
            self.cancel_btn.set_label(i18n.cfg.close)
            return
        self.entries = entries
        self.progress_box.set_visible(False)
        for entry in entries:
            change = i18n.t(
                "version_change",
                old=entry["old_version"],
                new=entry["new_version"],
            )
            row = Adw.ActionRow(
                title=GLib.markup_escape_text(entry["title"]),
                subtitle=GLib.markup_escape_text(change),
            )
            row.add_prefix(
                Gtk.Image.new_from_icon_name(config.cfg.icons.update_content)
            )
            self.list_box.append(row)
        self.heading.set_visible(True)
        self.scroll.set_visible(True)
        self.continue_btn.set_visible(self.apply_updates)

    def _start_update(self) -> None:
        """Apply the confirmed updates with progress."""
        if not self.entries:
            return
        self.heading.set_visible(False)
        self.scroll.set_visible(False)
        self.continue_btn.set_visible(False)
        self.cancel_btn.set_sensitive(False)
        self.progress_box.set_visible(True)
        label = i18n.cfg.updating_content
        self._set_progress(label, 0, 0)

        def report(current: int, total: int) -> None:
            GLib.idle_add(self._set_progress, label, current, total)

        run_async(
            lambda: self.service.content.update_entries(
                self.profile, self.section, self.entries, report
            ),
            self._updated,
        )

    def _updated(self, count: int | None, error: Exception | None) -> None:
        """Report the update result and close the dialog."""
        if self._closed:
            return
        self.on_finished(count or 0, error)
        self.close()
