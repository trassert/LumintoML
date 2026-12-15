"""Mod and resource pack actions for the selected profile."""

from __future__ import annotations

from typing import TYPE_CHECKING

from gi.repository import GLib

from modules import config, i18n
from modules.utils import confirm_destructive, run_async

if TYPE_CHECKING:
    from collections.abc import Callable

    from modules.minecraft_service import MinecraftService


class ContentActions:
    """Toggle, update, delete and manage content of the selected profile."""

    def __init__(
        self,
        parent,
        service: MinecraftService,
        selected_profile: Callable[[], str | None],
        selected_version: Callable[[], str | None],
        on_changed: Callable[[], None],
        toast: Callable[[str], None],
        progress: Callable[[str, int, int], None],
        progress_done: Callable[[], None],
        updates_checked: Callable[[str, set[str]], None],
        updated_item: Callable[[str, str], None],
    ):
        self.parent = parent
        self.service = service
        self.selected_profile = selected_profile
        self.selected_version = selected_version
        self.on_changed = on_changed
        self.toast = toast
        self.progress = progress
        self.progress_done = progress_done
        self.updates_checked = updates_checked
        self.updated_item = updated_item

    def _update_context(
        self, section: str
    ) -> tuple[str, str | None, str | None] | None:
        """Return profile, loader and game version for content updates."""
        profile = self.selected_profile()
        if not profile:
            return None
        if section == config.cfg.content.sections.mods:
            version = self.selected_version()
            if not version:
                return None
            return profile, self.service.profiles.loader(profile), version
        return profile, None, None

    def check_updates(self, section: str) -> None:
        """Check a content section and highlight available updates."""
        context = self._update_context(section)
        if not context:
            return
        profile, loader, version = context
        label = i18n.cfg.checking_updates
        self.progress(label, 0, 0)

        def report(current: int, total: int) -> None:
            GLib.idle_add(self.progress, label, current, total)

        run_async(
            lambda: self.service.content.check_updates(
                profile, section, loader, version, report
            ),
            lambda outdated, error: self._checked(section, outdated, error),
        )

    def _checked(
        self,
        section: str,
        outdated: set[str] | None,
        error: Exception | None,
    ) -> None:
        """Report the update check result."""
        self.progress_done()
        if error:
            self.toast(i18n.t("check_failed", error=error))
            return
        outdated = outdated or set()
        self.updates_checked(section, outdated)
        self.toast(
            i18n.t("updates_found", count=len(outdated))
            if outdated
            else i18n.cfg.no_updates
        )

    def update_all(self, section: str) -> None:
        """Update every compatible file in a content section."""
        context = self._update_context(section)
        if not context:
            return
        profile, loader, version = context
        label = i18n.cfg.updating_content
        self.progress(label, 0, 0)

        def report(current: int, total: int) -> None:
            GLib.idle_add(self.progress, label, current, total)

        run_async(
            lambda: self.service.content.update_all(
                profile, section, loader, version, report
            ),
            lambda count, error: self._all_updated(section, count, error),
        )

    def _all_updated(
        self,
        section: str,
        count: int | None,
        error: Exception | None,
    ) -> None:
        """Report the bulk update result."""
        self.progress_done()
        self.on_changed()
        self.updates_checked(section, set())
        if error:
            self.toast(i18n.t("update_failed", error=error))
            return
        self.toast(i18n.t("updated_count", count=count or 0))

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

    def update_mod(self, filename: str) -> None:
        """Update a mod to its latest compatible version."""
        context = self._update_context(config.cfg.content.sections.mods)
        if not context:
            return
        profile, loader, version = context
        run_async(
            lambda: self.service.content.update_mod(
                profile, filename, loader, version
            ),
            lambda changed, error: self._updated(
                config.cfg.content.sections.mods,
                changed,
                error,
                i18n.t("mod_updated", filename=filename),
                filename,
            ),
        )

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

    def update_resourcepack(self, filename: str) -> None:
        """Update a resource pack to its latest version."""
        context = self._update_context(
            config.cfg.content.sections.resourcepacks
        )
        if not context:
            return
        profile, _, _ = context
        run_async(
            lambda: self.service.content.update_resourcepack(profile, filename),
            lambda changed, error: self._updated(
                config.cfg.content.sections.resourcepacks,
                changed,
                error,
                i18n.t("resourcepack_updated", filename=filename),
                filename,
            ),
        )

    def _updated(
        self,
        section: str,
        changed: bool | None,
        error: Exception | None,
        updated: str,
        filename: str,
    ) -> None:
        """Report an update result and refresh content."""
        if error:
            self.toast(i18n.t("update_failed", error=error))
            return
        self.updated_item(section, filename)
        self.on_changed()
        self.toast(
            updated if changed else i18n.t("up_to_date", filename=filename)
        )

    def set_enabled_many(
        self, section: str, filenames: list[str], enabled: bool
    ) -> None:
        """Enable or disable selected content files."""
        profile = self.selected_profile()
        if not profile or not filenames:
            return
        self.service.content.set_enabled(profile, section, filenames, enabled)
        self.on_changed()
        self.toast(
            i18n.cfg.selected_enabled if enabled else i18n.cfg.selected_disabled
        )

    def delete_many(self, section: str, filenames: list[str]) -> None:
        """Confirm and delete selected content files."""
        profile = self.selected_profile()
        if not profile or not filenames:
            return
        confirm_destructive(
            self.parent,
            i18n.cfg.delete_selected_heading,
            i18n.t("delete_selected_body", count=len(filenames)),
            i18n.cfg.delete,
            lambda: self._delete_many(profile, section, filenames),
        )

    def _delete_many(
        self, profile: str, section: str, filenames: list[str]
    ) -> None:
        """Delete selected files and refresh."""
        self.service.content.delete_many(profile, section, filenames)
        self.on_changed()
        self.toast(i18n.t("deleted_selected", count=len(filenames)))
