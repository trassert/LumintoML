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


def pixbuf_from_bytes(data: bytes) -> GdkPixbuf.Pixbuf:
    """Decode image bytes directly into an icon-sized pixbuf."""
    size = responsive.max_scaled(config.cfg.layout.icon_size)
    stream = Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(data))
    return GdkPixbuf.Pixbuf.new_from_stream_at_scale(
        stream, size, size, False, None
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
