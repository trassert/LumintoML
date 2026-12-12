"""Profile lifecycle dialogs and operations."""

from __future__ import annotations

from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gtk  # noqa: E402

from modules import i18n  # noqa: E402
from modules.modpack_dialog import ModpackDialog  # noqa: E402
from modules.utils import ask_name, confirm_destructive  # noqa: E402

if TYPE_CHECKING:
    from collections.abc import Callable

    from modules.minecraft_service import MinecraftService


class ProfileActions:
    """Create, rename and delete profiles behind confirmation dialogs."""

    def __init__(self, parent: Gtk.Widget, service: MinecraftService):
        self.parent = parent
        self.service = service

    def choose(
        self,
        on_created: Callable[[str], None],
        on_modpack: Callable[[str, str | None], None],
    ) -> None:
        """Ask whether to create an empty profile or install a modpack."""
        dialog = Adw.AlertDialog(
            heading=i18n.cfg.new_profile,
            body=i18n.cfg.new_profile_choose,
        )
        dialog.add_response("cancel", i18n.cfg.cancel)
        dialog.add_response("empty", i18n.cfg.empty_profile)
        dialog.add_response("modpack", i18n.cfg.from_modpack)
        dialog.set_response_appearance(
            "modpack", Adw.ResponseAppearance.SUGGESTED
        )
        dialog.set_default_response("modpack")
        dialog.set_close_response("cancel")

        def on_response(_dialog, response: str) -> None:
            if response == "empty":
                self.create_empty(on_created)
            elif response == "modpack":
                self.create_from_modpack(on_modpack)

        dialog.connect("response", on_response)
        dialog.present(self.parent)

    def create_empty(self, on_created: Callable[[str], None]) -> None:
        """Prompt for a name and create an empty profile."""
        ask_name(
            self.parent,
            i18n.cfg.new_profile,
            i18n.cfg.new_profile_name_body,
            i18n.cfg.create,
            self.service.profiles.valid_name,
            lambda name: on_created(self.service.profiles.create(name).name),
        )

    def create_from_modpack(
        self, on_created: Callable[[str, str | None], None]
    ) -> None:
        """Open the modpack browser."""
        ModpackDialog(self.parent, self.service, on_created).present()

    def delete(self, name: str, on_deleted: Callable[[str], None]) -> None:
        """Confirm and delete a profile."""
        confirm_destructive(
            self.parent,
            i18n.cfg.delete_profile,
            i18n.t("delete_profile_body", name=name),
            i18n.cfg.delete,
            lambda: (self.service.profiles.delete(name), on_deleted(name)),
        )

    def rename(self, name: str, on_renamed: Callable[[str], None]) -> None:
        """Prompt for a new name and rename a profile."""
        ask_name(
            self.parent,
            i18n.cfg.rename_profile,
            i18n.t("rename_profile_body", name=name),
            i18n.cfg.rename,
            lambda new_name: self.service.profiles.valid_name(
                new_name, current=name
            ),
            lambda new_name: on_renamed(
                self.service.profiles.rename(name, new_name).name
            ),
            initial_value=name,
        )
