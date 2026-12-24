"""Manual UI scaling for typography and widget metrics."""

from __future__ import annotations

import contextlib
import weakref

import gi

gi.require_version("Gtk", "4.0")

from gi.repository import Gdk, Gtk  # noqa: E402

from modules import config  # noqa: E402


class Responsive:
    """Scale UI metrics and typography from a saved scale value."""

    def __init__(self):
        self.min_scale = float(config.cfg.responsive.min_scale)
        self.max_scale = float(config.cfg.responsive.max_scale)
        self.step = float(config.cfg.responsive.step)
        self.scale = self.snap(float(config.cfg.responsive.default_scale))
        self._provider = Gtk.CssProvider()
        self._installed = False
        self._targets: list[tuple[weakref.ReferenceType, dict[str, float]]] = []

    def load(self, settings) -> None:
        """Read the saved UI scale from settings."""
        saved = settings.get(config.cfg.settings.ui_scale_key)
        if saved is not None:
            with contextlib.suppress(TypeError, ValueError):
                self.scale = self.snap(float(saved))

    def snap(self, value: float) -> float:
        """Snap a scale value to the configured step and limits."""
        snapped = round(round(float(value) / self.step) * self.step, 4)
        return self._clamp(snapped)

    def install(self) -> None:
        """Install the font-size provider for the active scale."""
        if not self._installed:
            Gtk.StyleContext.add_provider_for_display(
                Gdk.Display.get_default(),
                self._provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )
            self._installed = True
        self._update_css()

    def set_scale(self, scale: float) -> None:
        """Apply a new scale to typography and bound widget metrics."""
        scale = self.snap(scale)
        if abs(scale - self.scale) < 1e-6:
            return
        self.scale = scale
        if self._installed:
            self._update_css()
        alive = []
        for ref, props in self._targets:
            widget = ref()
            if widget is not None:
                self._apply(widget, props)
                alive.append((ref, props))
        self._targets = alive

    def scaled(self, value: float) -> int:
        """Scale a pixel value for the active scale."""
        return max(1, round(value * self.scale))

    def max_scaled(self, value: float) -> int:
        """Scale a pixel value for the largest supported scale."""
        return max(1, round(value * self.max_scale))

    def bind(self, widget, **props: float) -> None:
        """Register widget properties that follow the active scale."""
        self._targets.append((weakref.ref(widget), props))
        self._apply(widget, props)

    def _clamp(self, value: float) -> float:
        return min(max(value, self.min_scale), self.max_scale)

    def _update_css(self) -> None:
        self._provider.load_from_data(
            f"window {{ font-size: {self.scale}em; }}".encode()
        )

    def _apply(self, widget, props: dict[str, float]) -> None:
        for prop, value in props.items():
            widget.set_property(prop.replace("_", "-"), self.scaled(value))


responsive = Responsive()
