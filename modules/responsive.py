"""Responsive sizing for windows of different sizes."""

from __future__ import annotations

import weakref

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw  # noqa: E402

from modules import config  # noqa: E402


class Responsive:
    """Scale bound widget metrics and typography by window size tier."""

    def __init__(self):
        self.tiers = config.cfg.responsive.tiers
        self.default_tier = config.cfg.responsive.default_tier
        self.prefix = config.cfg.responsive.css_class_prefix
        self.tier = self.default_tier
        self.scale = float(self.tiers[self.default_tier].scale)
        self.max_scale = max(float(tier.scale) for tier in self.tiers.values())
        self._targets: list[tuple[weakref.ReferenceType, dict[str, float]]] = []
        self._windows: list[weakref.ReferenceType] = []

    def css_class(self, tier: str) -> str:
        """Return the CSS class name for a tier."""
        return f"{self.prefix}{tier}"

    def scaled(self, value: float) -> int:
        """Scale a pixel value for the active tier."""
        return max(1, round(value * self.scale))

    def max_scaled(self, value: float) -> int:
        """Scale a pixel value for the largest tier."""
        return max(1, round(value * self.max_scale))

    def stylesheet(self) -> str:
        """Generate tier font-size rules for the stylesheet."""
        return "\n".join(
            f"window.{self.css_class(name)} {{ font-size: {tier.scale}em; }}"
            for name, tier in self.tiers.items()
        )

    def bind(self, widget, **props: float) -> None:
        """Register widget properties that follow the active scale."""
        self._targets.append((weakref.ref(widget), props))
        self._apply(widget, props)

    def style(self, window) -> None:
        """Apply the active tier class to a top-level window."""
        self._windows.append(weakref.ref(window))
        window.add_css_class(self.css_class(self.tier))

    def attach(self, window) -> None:
        """Style a window and switch tiers when its width crosses limits."""
        self.style(window)
        for name, tier in self.tiers.items():
            if name == self.default_tier:
                continue
            breakpoint = Adw.Breakpoint.new(
                Adw.BreakpointCondition.parse(tier.condition)
            )
            breakpoint.connect("apply", lambda *_, t=name: self.set_tier(t))
            breakpoint.connect(
                "unapply", lambda *_, t=name: self._leave_tier(t)
            )
            window.add_breakpoint(breakpoint)

    def set_tier(self, tier: str) -> None:
        """Switch the active tier and update windows and bound metrics."""
        if tier not in self.tiers or tier == self.tier:
            return
        previous = self.css_class(self.tier)
        self.tier = tier
        self.scale = float(self.tiers[tier].scale)
        current = self.css_class(tier)
        alive_windows = []
        for ref in self._windows:
            window = ref()
            if window is not None:
                window.remove_css_class(previous)
                window.add_css_class(current)
                alive_windows.append(ref)
        self._windows = alive_windows
        alive_targets = []
        for ref, props in self._targets:
            widget = ref()
            if widget is not None:
                self._apply(widget, props)
                alive_targets.append((ref, props))
        self._targets = alive_targets

    def _leave_tier(self, tier: str) -> None:
        if self.tier == tier:
            self.set_tier(self.default_tier)

    def _apply(self, widget, props: dict[str, float]) -> None:
        for prop, value in props.items():
            widget.set_property(prop.replace("_", "-"), self.scaled(value))


responsive = Responsive()
