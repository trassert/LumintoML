"""Export dialog with remembered metadata and selectable profile entries."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Pango", "1.0")

from gi.repository import Adw, Gio, GLib, Gtk, Pango  # noqa: E402

from modules import config, i18n  # noqa: E402
from modules.responsive import responsive  # noqa: E402
from modules.utils import run_async  # noqa: E402

if TYPE_CHECKING:
    from collections.abc import Callable

    from modules.minecraft_service import MinecraftService


class ExportDialog(Adw.Window):
    """Collect export metadata and write a .zip or .mrpack archive."""

    def __init__(
        self,
        parent: Gtk.Widget,
        service: MinecraftService,
        profile: str,
        toast: Callable[[str], None],
        author: str = "",
    ):
        super().__init__(
            transient_for=parent,
            title=i18n.cfg.export_title,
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
        self.service = service
        self.exports = service.exports
        self.profile = profile
        self.toast = toast
        self.default_author = author
        self.saved = self.exports.saved(profile)
        self.icon_path: str | None = self.saved.get(
            config.cfg.export.icon_key
        ) or self._profile_icon(profile)

        self.icon_button = Gtk.Button(
            icon_name=config.cfg.icons.folder_open,
            tooltip_text=i18n.cfg.export_choose_icon,
        )
        self.icon_button.add_css_class("flat")
        self.icon_button.set_valign(Gtk.Align.CENTER)
        self.icon_button.connect("clicked", self._choose_icon)
        self.icon_label = Gtk.Label(
            label=self._icon_label(),
            xalign=1,
            ellipsize=Pango.EllipsizeMode.END,
            max_width_chars=config.cfg.layout.nick_max_width,
        )
        self.icon_label.add_css_class("dim-label")
        icon_row = Adw.ActionRow(title=i18n.cfg.export_icon)
        icon_row.add_suffix(self.icon_label)
        icon_row.add_suffix(self.icon_button)

        self.checks: dict[str, Gtk.CheckButton] = {}
        selection = set(self.saved.get(config.cfg.export.selection_key, []))
        self.selection_group = Adw.PreferencesGroup(title=i18n.cfg.export_files)
        for name in self.exports.entries(profile):
            check = Gtk.CheckButton(active=name in selection)
            check.set_valign(Gtk.Align.CENTER)
            path = self.exports.profiles.directory(profile) / name
            icon = (
                config.cfg.icons.folder
                if path.is_dir()
                else config.cfg.icons.file
            )
            row = Adw.ActionRow(title=name)
            row.add_prefix(Gtk.Image.new_from_icon_name(icon))
            row.add_suffix(check)
            row.set_activatable_widget(check)
            self.selection_group.add(row)
            self.checks[name] = check

        self.name_row = Adw.EntryRow(title=i18n.cfg.export_name)
        self.name_row.set_text(self.saved.get(config.cfg.export.name_key, ""))
        self.version_row = Adw.EntryRow(title=i18n.cfg.export_version)
        self.version_row.set_text(
            self.saved.get(config.cfg.export.version_key, "")
        )
        self.author_row = Adw.EntryRow(title=i18n.cfg.export_author)
        author = self.saved.get(config.cfg.export.author_key, "")
        if not author:
            author = self.default_author
        self.author_row.set_text(author)
        fields = Adw.PreferencesGroup()
        fields.add(self.name_row)
        fields.add(self.version_row)
        fields.add(self.author_row)
        fields.add(icon_row)

        self.status_label = Gtk.Label(xalign=0, wrap=True, visible=False)
        self.status_label.add_css_class("dim-label")
        self.progress_bar = Gtk.ProgressBar(visible=False)

        self.zip_button = Gtk.Button(label=i18n.cfg.export_zip)
        self.zip_button.connect("clicked", lambda *_: self._start("zip"))
        self.mrpack_button = Gtk.Button(label=i18n.cfg.export_mrpack)
        self.mrpack_button.add_css_class("suggested-action")
        self.mrpack_button.connect("clicked", lambda *_: self._start("mrpack"))
        self.cancel_button = Gtk.Button(label=i18n.cfg.cancel)
        self.cancel_button.connect("clicked", lambda *_: self.close())
        buttons = Gtk.Box(
            spacing=config.cfg.layout.row_spacing, halign=Gtk.Align.END
        )
        buttons.append(self.cancel_button)
        buttons.append(self.zip_button)
        buttons.append(self.mrpack_button)

        page = Adw.PreferencesPage()
        page.add(fields)
        page.add(self.selection_group)

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(
            Adw.HeaderBar(
                title_widget=Adw.WindowTitle(title=i18n.cfg.export_title)
            )
        )
        bottom = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=config.cfg.layout.popover_spacing,
            margin_top=config.cfg.layout.popover_margin,
            margin_bottom=config.cfg.layout.popover_margin,
            margin_start=config.cfg.layout.group_spacing,
            margin_end=config.cfg.layout.group_spacing,
        )
        bottom.append(self.status_label)
        bottom.append(self.progress_bar)
        bottom.append(buttons)
        toolbar.add_bottom_bar(bottom)
        toolbar.set_bottom_bar_style(Adw.ToolbarStyle.FLAT)
        toolbar.set_content(page)
        self.set_content(toolbar)
        self.connect("close-request", self._on_close)

    def _profile_icon(self, profile: str) -> str | None:
        """Return the profile icon path as a string, if present."""
        icon = self.exports.profiles.icon(profile)
        return str(icon) if icon else None

    def _icon_label(self) -> str:
        """Return the display name of the selected icon."""
        return Path(self.icon_path).name if self.icon_path else i18n.cfg.none

    def _choose_icon(self, *_args) -> None:
        """Open a file chooser for the modpack icon in the profile folder."""
        dialog = Gtk.FileDialog(title=i18n.cfg.export_icon)
        dialog.set_initial_folder(
            Gio.File.new_for_path(
                str(self.exports.profiles.directory(self.profile))
            )
        )
        image_filter = Gtk.FileFilter(name=i18n.cfg.export_images)
        image_filter.add_mime_type("image/*")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(image_filter)
        dialog.set_filters(filters)

        def on_done(source: Gtk.FileDialog, result) -> None:
            try:
                chosen = source.open_finish(result)
            except Exception:
                return
            if chosen and chosen.get_path():
                self.icon_path = chosen.get_path()
                self.icon_label.set_label(self._icon_label())

        dialog.open(self, None, on_done)

    def _meta(self) -> dict:
        """Collect the form values into an export metadata dict."""
        return {
            config.cfg.export.name_key: self.name_row.get_text().strip()
            or self.profile,
            config.cfg.export.version_key: self.version_row.get_text().strip()
            or config.cfg.export.default_version,
            config.cfg.export.author_key: self.author_row.get_text().strip(),
            config.cfg.export.icon_key: self.icon_path,
            config.cfg.export.selection_key: [
                name
                for name, check in self.checks.items()
                if check.get_active()
            ],
        }

    def _start(self, kind: str) -> None:
        """Validate selection and open a save dialog for the archive."""
        meta = self._meta()
        if not meta[config.cfg.export.selection_key]:
            self._show_status(i18n.cfg.export_empty_selection)
            return
        self.exports.remember(self.profile, meta)
        dialog = Gtk.FileDialog(title=i18n.cfg.export_title)
        suffix = "zip" if kind == "zip" else "mrpack"
        dialog.set_initial_name(
            f"{meta[config.cfg.export.name_key]}-"
            f"{meta[config.cfg.export.version_key]}.{suffix}"
        )

        def on_done(source: Gtk.FileDialog, result) -> None:
            try:
                chosen = source.save_finish(result)
            except Exception:
                return
            if chosen and chosen.get_path():
                self._export(kind, Path(chosen.get_path()), meta)

        dialog.save(self, None, on_done)

    def _export(self, kind: str, destination: Path, meta: dict) -> None:
        """Run the archive export asynchronously with a status label."""
        self._set_busy(True)
        self._show_status(i18n.cfg.exporting)
        self.progress_bar.set_fraction(0.0)
        self.progress_bar.set_visible(True)
        selection = meta[config.cfg.export.selection_key]

        def progress(current: int, total: int) -> None:
            GLib.idle_add(self._set_progress, current, total)

        def work() -> Path:
            if kind == "zip":
                return self.exports.export_zip(
                    self.profile, selection, destination, progress
                )
            return self.exports.export_mrpack(
                self.profile, selection, destination, meta, progress
            )

        run_async(work, self._finished)

    def _set_progress(self, current: int, total: int) -> None:
        """Update the export progress bar from a worker thread callback."""
        self.progress_bar.set_fraction(current / total if total else 0.0)

    def _set_busy(self, busy: bool) -> None:
        """Disable inputs while an export is in progress."""
        for button in (self.zip_button, self.mrpack_button, self.cancel_button):
            button.set_sensitive(not busy)

    def _show_status(self, text: str) -> None:
        """Show a status line under the form."""
        self.status_label.set_text(text)
        self.status_label.set_visible(bool(text))

    def _finished(self, path: Path | None, error: Exception | None) -> None:
        """Report the export result and close on success."""
        self._set_busy(False)
        self.progress_bar.set_visible(False)
        if error:
            self._show_status(i18n.t("export_failed", error=error))
            return
        self.toast(i18n.t("exported", path=str(path)))
        self.close()

    def _on_close(self, *_args) -> bool:
        """Persist the current form values when the dialog is closed."""
        meta = self._meta()
        if not meta[config.cfg.export.selection_key]:
            meta[config.cfg.export.selection_key] = self.saved.get(
                config.cfg.export.selection_key,
                self.exports.default_selection(),
            )
        self.exports.remember(self.profile, meta)
        return False
