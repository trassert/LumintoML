"""Mod and resource pack actions for the selected profile."""

from __future__ import annotations

from typing import TYPE_CHECKING

from modules import i18n
from modules.utils import confirm_destructive

if TYPE_CHECKING:
    from collections.abc import Callable

    from modules.minecraft_service import MinecraftService


class ContentActions:
    """Toggle and delete content of the currently selected profile."""

    def __init__(
        self,
        parent,
        service: MinecraftService,
        selected_profile: Callable[[], str | None],
        on_changed: Callable[[], None],
        toast: Callable[[str], None],
    ):
        self.parent = parent
        self.service = service
        self.selected_profile = selected_profile
        self.on_changed = on_changed
        self.toast = toast

    def toggle_mod(self, filename: str) -> None:
        """Toggle a mod file of the current profile."""
        profile = self.selected_profile()
        if profile:
            self.service.content.toggle_mod(profile, filename)
            self.on_changed()

    def delete_mod(self, filename: str) -> None:
        """Confirm and delete a mod file."""
        profile = self.selected_profile()
        if not profile:
            return
        confirm_destructive(
            self.parent,
            i18n.cfg.delete_mod_heading,
            i18n.t("delete_mod_body", filename=filename),
            i18n.cfg.delete,
            lambda: self._delete_mod(profile, filename),
        )

    def _delete_mod(self, profile: str, filename: str) -> None:
        """Delete a mod file and refresh."""
        self.service.content.delete_mod(profile, filename)
        self.on_changed()
        self.toast(i18n.t("mod_deleted", filename=filename))

    def toggle_resourcepack(self, filename: str) -> None:
        """Toggle a resource pack of the current profile."""
        profile = self.selected_profile()
        if profile:
            self.service.content.toggle_resourcepack(profile, filename)
            self.on_changed()

    def delete_resourcepack(self, filename: str) -> None:
        """Confirm and delete a resource pack file."""
        profile = self.selected_profile()
        if not profile:
            return
        confirm_destructive(
            self.parent,
            i18n.cfg.delete_resourcepack_heading,
            i18n.t("delete_resourcepack_body", filename=filename),
            i18n.cfg.delete,
            lambda: self._delete_resourcepack(profile, filename),
        )

    def _delete_resourcepack(self, profile: str, filename: str) -> None:
        """Delete a resource pack and refresh."""
        self.service.content.delete_resourcepack(profile, filename)
        self.on_changed()
        self.toast(i18n.t("resourcepack_deleted", filename=filename))
