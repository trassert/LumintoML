"""Shared helpers: async work, file manager, dialogs and images."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

from gi.repository import Adw, GdkPixbuf, Gio, GLib, Gtk

from modules import config, i18n
from modules.responsive import responsive

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


def set_accessible_label(widget: Gtk.Widget, label: str) -> None:
    """Set an accessible name for an icon-only or ambiguous control."""
    widget.update_property([Gtk.AccessibleProperty.LABEL], [label])


def rounded_pixbuf(pixbuf: GdkPixbuf.Pixbuf, radius: int) -> GdkPixbuf.Pixbuf:
    """Return a pixbuf with rounded transparent corners."""
    if not pixbuf.get_has_alpha():
        pixbuf = pixbuf.add_alpha(True, 0, 0, 0)
    width, height = pixbuf.get_width(), pixbuf.get_height()
    radius = min(radius, width // 2, height // 2)
    if radius <= 0 or pixbuf.get_bits_per_sample() != 8:
        return pixbuf
    rowstride = pixbuf.get_rowstride()
    data = bytearray(pixbuf.get_pixels())
    for flip_y in (False, True):
        for flip_x in (False, True):
            for y in range(radius):
                py = height - 1 - y if flip_y else y
                for x in range(radius):
                    px = width - 1 - x if flip_x else x
                    dx, dy = radius - (x + 0.5), radius - (y + 0.5)
                    dist = (dx * dx + dy * dy) ** 0.5
                    if dist <= radius - 0.5:
                        continue
                    coverage = min(1.0, max(0.0, radius + 0.5 - dist))
                    index = py * rowstride + px * 4 + 3
                    data[index] = round(data[index] * coverage)
    return GdkPixbuf.Pixbuf.new_from_bytes(
        GLib.Bytes.new(bytes(data)),
        pixbuf.get_colorspace(),
        True,
        pixbuf.get_bits_per_sample(),
        width,
        height,
        rowstride,
    )


def pixbuf_from_bytes(data: bytes) -> GdkPixbuf.Pixbuf:
    """Decode image bytes directly into a rounded icon-sized pixbuf."""
    size = responsive.max_scaled(config.cfg.layout.icon_size)
    stream = Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(data))
    pixbuf = GdkPixbuf.Pixbuf.new_from_stream_at_scale(
        stream, size, size, False, None
    )
    return rounded_pixbuf(
        pixbuf, responsive.max_scaled(config.cfg.layout.icon_radius)
    )


def run_async(work: Callable, done: Callable | None = None) -> None:
    """Run work in a thread, then call done(result, error) on the main loop."""

    def target() -> None:
        try:
            result, error = work(), None
        except Exception as exc:
            result, error = None, exc
        if done is not None:
            GLib.idle_add(done, result, error)

    threading.Thread(target=target, daemon=True).start()


def open_folder(window: Gtk.Window, path: Path) -> None:
    """Open a directory in the system file manager."""
    path.mkdir(parents=True, exist_ok=True)
    Gtk.FileLauncher.new(Gio.File.new_for_path(str(path))).launch(
        window, None, None
    )


def confirm_destructive(
    parent: Gtk.Widget,
    heading: str,
    body: str,
    action: str,
    on_accept: Callable[[], None],
) -> None:
    """Show a destructive confirmation dialog."""
    dialog = Adw.AlertDialog(heading=heading, body=body)
    dialog.add_response("cancel", i18n.cfg.cancel)
    dialog.add_response("delete", action)
    dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
    dialog.set_close_response("cancel")
    dialog.connect(
        "response",
        lambda _dialog, response: on_accept() if response == "delete" else None,
    )
    dialog.present(parent)


def ask_name(
    parent: Gtk.Widget,
    heading: str,
    body: str,
    action: str,
    validate: Callable[[str], bool],
    on_accept: Callable[[str], None],
    initial_value: str = "",
) -> None:
    """Show a name prompt with a validated suggested response."""
    entry = Gtk.Entry(placeholder_text=heading, activates_default=True)
    if initial_value:
        entry.set_text(initial_value)
    dialog = Adw.AlertDialog(heading=heading, body=body)
    dialog.set_extra_child(entry)
    dialog.add_response("cancel", i18n.cfg.cancel)
    dialog.add_response("accept", action)
    dialog.set_response_appearance("accept", Adw.ResponseAppearance.SUGGESTED)
    dialog.set_default_response("accept")
    dialog.set_close_response("cancel")
    dialog.set_response_enabled("accept", False)
    entry.connect(
        "changed",
        lambda *_: dialog.set_response_enabled(
            "accept", validate(entry.get_text().strip())
        ),
    )

    def on_response(_dialog, response: str) -> None:
        if response == "accept":
            on_accept(entry.get_text().strip())

    dialog.connect("response", on_response)
    dialog.present(parent)
