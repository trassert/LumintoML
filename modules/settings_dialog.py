"""Application settings window."""

from __future__ import annotations

from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gdk, GdkPixbuf, GLib, Gtk  # noqa: E402

from modules import config, i18n  # noqa: E402
from modules.responsive import responsive  # noqa: E402
from modules.utils import set_accessible_label  # noqa: E402

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from modules.settings import Settings


class SettingsDialog(Adw.PreferencesWindow):
    """Language and Java preferences window."""

    def __init__(
        self,
        parent: Gtk.Window,
        settings: Settings | None,
        on_changed: Callable[[], None],
    ):
        super().__init__(
            title=i18n.cfg.settings,
            transient_for=parent,
            modal=True,
            default_width=config.cfg.layout.settings_width,
            default_height=config.cfg.layout.settings_height,
        )
        responsive.bind(
            self,
            default_width=config.cfg.layout.settings_width,
            default_height=config.cfg.layout.settings_height,
        )
        self.on_changed = on_changed
        self.settings = settings
        self._syncing_scale = False
        self._scale_source: int | None = None
        self._pending_scale = responsive.scale
        self.group = Adw.PreferencesGroup(title=i18n.cfg.general)
        self.row = Adw.ActionRow(title=i18n.cfg.language)
        self.row.set_subtitle(i18n.cfg.select_language)

        labels = [locale[1] for locale in config.cfg.i18n.locales]
        self.selector = Gtk.DropDown.new_from_strings(labels)
        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", self._setup_language_item)
        factory.connect("bind", self._bind_language_item)
        self.selector.set_factory(factory)
        self.selector.set_list_factory(factory)
        self.selector.set_valign(Gtk.Align.CENTER)
        self.selector.set_selected(self._current_index())
        self.selector.connect("notify::selected", self._on_selected)

        self.row.add_suffix(self.selector)
        self.group.add(self.row)

        self.scale_row = Adw.ActionRow(
            title=i18n.cfg.ui_scale,
            subtitle=i18n.cfg.ui_scale_desc,
        )
        self.scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL,
            responsive.min_scale,
            responsive.max_scale,
            config.cfg.responsive.step,
        )
        self.scale.set_size_request(config.cfg.responsive.slider_width, -1)
        self.scale.set_draw_value(False)
        self.scale.set_valign(Gtk.Align.CENTER)
        self.scale.set_value(responsive.scale)
        set_accessible_label(self.scale, i18n.cfg.ui_scale)
        wheel = Gtk.EventControllerScroll.new(
            Gtk.EventControllerScrollFlags.BOTH_AXES
        )
        wheel.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        wheel.connect("scroll", lambda *_args: True)
        self.scale.add_controller(wheel)
        self.scale_value = Gtk.Label(
            label=self._scale_label(responsive.scale),
            width_chars=config.cfg.layout.scale_label_width,
        )
        scale_box = Gtk.Box(
            spacing=config.cfg.layout.row_spacing,
            valign=Gtk.Align.CENTER,
        )
        scale_box.append(self.scale)
        scale_box.append(self.scale_value)
        self.scale_row.add_suffix(scale_box)
        self.scale.connect("value-changed", self._on_scale_changed)
        self.group.add(self.scale_row)
        self.connect("close-request", self._on_close)

        self.java_group = Adw.PreferencesGroup(title=i18n.cfg.java)
        self.ipv6_row = Adw.ActionRow(title=i18n.cfg.use_ipv6)
        self.ipv6_row.set_subtitle(i18n.cfg.use_ipv6_tooltip)
        self.ipv6_switch = Gtk.Switch(
            valign=Gtk.Align.CENTER,
            active=bool(
                self.settings
                and self.settings.get(config.cfg.settings.java_ipv6_key)
            ),
        )
        self.ipv6_switch.connect("notify::active", self._on_ipv6_toggled)
        set_accessible_label(self.ipv6_switch, i18n.cfg.use_ipv6)
        self.ipv6_row.add_suffix(self.ipv6_switch)
        self.ipv6_row.set_activatable_widget(self.ipv6_switch)
        self.java_group.add(self.ipv6_row)

        page = Adw.PreferencesPage()
        page.add(self.group)
        page.add(self.java_group)
        self.add(page)

    def _flag_path(self, locale: list) -> Path | None:
        """Return the flag image path of a locale, if configured."""
        if len(locale) < 3 or not locale[2]:
            return None
        return (
            config.ROOT
            / config.cfg.i18n.flags_dir
            / f"{locale[2]}{config.cfg.i18n.flag_ext}"
        )

    def _setup_language_item(
        self, _factory: Gtk.SignalListItemFactory, item: Gtk.ListItem
    ) -> None:
        """Create the flag and language label of a dropdown row."""
        box = Gtk.Box(
            spacing=config.cfg.layout.row_spacing,
            valign=Gtk.Align.CENTER,
        )
        image = Gtk.Image(valign=Gtk.Align.CENTER)
        responsive.bind(image, pixel_size=config.cfg.layout.flag_width)
        box.append(image)
        box.append(Gtk.Label())
        item.set_child(box)

    def _bind_language_item(
        self, _factory: Gtk.SignalListItemFactory, item: Gtk.ListItem
    ) -> None:
        """Fill a dropdown row with the matching flag and language name."""
        position = item.get_position()
        locales = config.cfg.i18n.locales
        if position < 0 or position >= len(locales):
            return
        locale = locales[position]
        box = item.get_child()
        image = box.get_first_child()
        label = image.get_next_sibling()
        label.set_label(locale[1])
        flag = self._flag_path(locale)
        if flag is not None and flag.exists():
            pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                str(flag),
                responsive.max_scaled(config.cfg.layout.flag_width),
                responsive.max_scaled(config.cfg.layout.flag_height),
                False,
            )
            image.set_from_paintable(Gdk.Texture.new_for_pixbuf(pix))
            image.set_visible(True)
        else:
            image.set_visible(False)

    def _current_index(self) -> int:
        """Return the index of the active locale."""
        manager = i18n.get()
        current = manager.locale if manager else config.cfg.i18n.default_locale
        for index, (code, *_) in enumerate(config.cfg.i18n.locales):
            if code == current:
                return index
        return 0

    def _on_selected(self, selector: Gtk.DropDown, _param) -> None:
        """Persist the selected locale and refresh the interface."""
        code = config.cfg.i18n.locales[selector.get_selected()][0]
        manager = i18n.get()
        if manager:
            manager.set_locale(code)
        self.on_changed()

    def _scale_label(self, value: float) -> str:
        """Format a scale value as a percentage."""
        return f"{round(value * 100)}%"

    def _on_scale_changed(self, slider: Gtk.Scale) -> None:
        """Snap the slider step and schedule applying the scale."""
        if self._syncing_scale:
            return
        value = responsive.snap(slider.get_value())
        if abs(value - slider.get_value()) > 1e-6:
            self._syncing_scale = True
            slider.set_value(value)
            self._syncing_scale = False
        self._pending_scale = value
        self.scale_value.set_label(self._scale_label(value))
        if self._scale_source is not None:
            GLib.source_remove(self._scale_source)
        self._scale_source = GLib.timeout_add(
            config.cfg.responsive.apply_delay, self._apply_scale
        )

    def _apply_scale(self) -> bool:
        """Apply and persist the pending scale after the slider settles."""
        self._scale_source = None
        responsive.set_scale(self._pending_scale)
        if self.settings:
            self.settings.set(
                config.cfg.settings.ui_scale_key, self._pending_scale
            )
        return False

    def _on_close(self, *_args) -> bool:
        """Flush a pending scale before closing the window."""
        if self._scale_source is not None:
            GLib.source_remove(self._scale_source)
            self._scale_source = None
        self._apply_scale()
        return False

    def _on_ipv6_toggled(self, switch: Gtk.Switch, _param) -> None:
        """Persist the IPv6 preference."""
        if self.settings:
            self.settings.set(
                config.cfg.settings.java_ipv6_key, switch.get_active()
            )

    def apply_labels(self) -> None:
        """Re-apply translated labels after a locale change."""
        self.set_title(i18n.cfg.settings)
        self.group.set_title(i18n.cfg.general)
        self.row.set_title(i18n.cfg.language)
        self.row.set_subtitle(i18n.cfg.select_language)
        self.scale_row.set_title(i18n.cfg.ui_scale)
        self.scale_row.set_subtitle(i18n.cfg.ui_scale_desc)
        set_accessible_label(self.scale, i18n.cfg.ui_scale)
        self.java_group.set_title(i18n.cfg.java)
        self.ipv6_row.set_title(i18n.cfg.use_ipv6)
        self.ipv6_row.set_subtitle(i18n.cfg.use_ipv6_tooltip)
        set_accessible_label(self.ipv6_switch, i18n.cfg.use_ipv6)
