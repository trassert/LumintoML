"""Instance page widget for version/loader/mod management."""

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
    """Loader, version and installed state of one instance."""

    def __init__(
        self,
        on_version_changed: Callable,
        on_loader_changed: Callable,
        on_add_mod: Callable,
        on_delete_mod: Callable[[str], None],
    ):
        super().__init__(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=config.cfg.layout.content_spacing,
            margin_top=config.cfg.layout.content_margin,
            margin_bottom=config.cfg.layout.content_margin,
            margin_start=12,
            margin_end=12,
        )
        self.loader = config.cfg.loaders.vanilla
        self.version: str | None = None
        self.install_id: str | None = None
        self.installed = False
        self.on_loader_changed = on_loader_changed
        self.on_version_changed = on_version_changed
        self.on_add_mod = on_add_mod
        self.on_delete_mod = on_delete_mod
        self._current_mods_sig: tuple | None = ()

        self.switcher = Adw.ToggleGroup(
            homogeneous=True, can_shrink=True, halign=Gtk.Align.CENTER
        )
        self.switcher.add_css_class("round")
        for lid, title in config.cfg.loaders.list:
            t = Adw.Toggle()
            t.set_name(lid)
            t.set_label(title)
            self.switcher.add(t)
        self.switcher.set_active_name(config.cfg.loaders.vanilla)
        self.switcher.connect(
            "notify::active-name", lambda *_: self._on_loader_changed()
        )

        self.version_row = Adw.ComboRow(title=i18n.t("minecraft_version"))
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
        self.state_row = Adw.ActionRow(title=i18n.t("status"))
        self.state_row.add_prefix(self.state_icon)
        self.state_row.add_suffix(self.state_label)

        self.mods_row = Adw.ExpanderRow(title=i18n.t("mods"), visible=False)
        self.mods_row.set_icon_name(config.cfg.icons.mod)
        self.add_mod_btn = Gtk.Button(
            icon_name=config.cfg.icons.add,
            tooltip_text=i18n.t("add_mod"),
            valign=Gtk.Align.CENTER,
        )
        self.add_mod_btn.add_css_class("flat")
        self.add_mod_btn.connect("clicked", lambda *_: self.on_add_mod())
        self.mods_row.add_suffix(self.add_mod_btn)
        self._mod_rows: list[Adw.ActionRow] = []

        group = Adw.PreferencesGroup()
        group.add(self.version_row)
        group.add(self.state_row)
        group.add(self.mods_row)
        self.append(self.switcher)
        self.append(group)

    def set_loader(self, loader: str) -> None:
        self.switcher.set_active_name(loader)

    def apply_labels(self) -> None:
        self.version_row.set_title(i18n.t("minecraft_version"))
        self.state_row.set_title(i18n.t("status"))
        self.mods_row.set_title(i18n.t("mods"))
        self.add_mod_btn.set_tooltip_text(i18n.t("add_mod"))
        self._current_mods_sig = None

    def _on_loader_changed(self) -> None:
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
        if loader != self.loader:
            return
        model = Gtk.StringList.new(versions)
        self.version_row.set_model(model)
        self.version_row.set_sensitive(bool(versions))
        if versions:
            if preferred and preferred in versions:
                idx = versions.index(preferred)
            elif installed_ids and (
                matches := [v for v in versions if v in installed_ids]
            ):
                idx = versions.index(matches[0])
            else:
                idx = 0
            self.version_row.set_selected(idx)

    def set_state(
        self,
        version: str | None,
        install_id: str | None,
        installed: bool,
        loading: bool,
    ) -> None:
        self.version, self.install_id, self.installed = (
            version,
            install_id,
            installed,
        )
        if loading:
            text, icon = i18n.t("loading_versions"), config.cfg.icons.download
        elif not version:
            text, icon = (
                i18n.t("no_version_available"),
                config.cfg.icons.download,
            )
        elif installed:
            text, icon = (
                f"{i18n.t('ready_to_play')} · {install_id}",
                config.cfg.icons.check,
            )
        else:
            text, icon = (
                f"{i18n.t('not_installed')} · {install_id}",
                config.cfg.icons.download,
            )

        if self.state_label.get_text() != text:
            self.state_label.set_text(text)
        self.state_icon.set_from_icon_name(icon)
        self.state_label.remove_css_class("success")
        if installed and not loading:
            self.state_label.add_css_class("success")

    def set_mods(
        self, mods: list[dict], on_toggle: Callable[[str], None]
    ) -> None:
        show = self.loader != config.cfg.loaders.vanilla
        self.mods_row.set_visible(show)
        if not show:
            return

        sig = tuple((m["filename"], m["enabled"]) for m in mods)
        if sig == self._current_mods_sig:
            return
        self._current_mods_sig = sig

        self.mods_row.set_subtitle(
            f"{len(mods)} {i18n.t('installed_suffix')}"
            if mods
            else i18n.t("no_mods")
        )
        for row in self._mod_rows:
            self.mods_row.remove(row)
        self._mod_rows.clear()

        for mod in mods:
            title = GLib.markup_escape_text(mod["title"])
            row = Adw.ActionRow(title=title)
            image = Gtk.Image.new_from_icon_name(config.cfg.icons.mod)
            if mod["icon_bytes"]:
                with contextlib.suppress(GLib.Error):
                    image.set_from_pixbuf(pixbuf_from_bytes(mod["icon_bytes"]))
            row.add_prefix(image)

            switch = Gtk.Switch(active=mod["enabled"], valign=Gtk.Align.CENTER)
            switch.connect(
                "state-set",
                lambda _sw, _st, fn=mod["filename"]: (on_toggle(fn), False)[1],
            )
            delete_btn = Gtk.Button(
                icon_name=config.cfg.icons.remove,
                tooltip_text=i18n.t("delete_mod"),
                valign=Gtk.Align.CENTER,
            )
            delete_btn.add_css_class("flat")
            delete_btn.connect(
                "clicked",
                lambda _b, fn=mod["filename"]: self.on_delete_mod(fn),
            )
            suffix = Gtk.Box(spacing=8, halign=Gtk.Align.END)
            suffix.append(delete_btn)
            suffix.append(switch)
            row.add_suffix(suffix)
            self.mods_row.add_row(row)
            self._mod_rows.append(row)
