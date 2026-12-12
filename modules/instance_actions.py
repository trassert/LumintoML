"""Install and launch actions for the selected instance."""

from __future__ import annotations

from typing import TYPE_CHECKING

from gi.repository import GLib

from modules import i18n
from modules.utils import run_async

if TYPE_CHECKING:
    from collections.abc import Callable

    from modules.action_bar import ActionBar
    from modules.minecraft_service import MinecraftService


class InstanceActions:
    """Install and launch an instance while updating the action bar."""

    def __init__(
        self,
        service: MinecraftService,
        bar: ActionBar,
        set_busy: Callable,
        toast: Callable[[str], None],
        on_installed: Callable[[str], None],
    ):
        self.service = service
        self.bar = bar
        self.set_busy = set_busy
        self.toast = toast
        self.on_installed = on_installed
        self.progress_max = 1

    def install(
        self, profile: str, version: str, loader: str, loader_version: str
    ) -> None:
        """Install the selected version and loader."""
        self.bar.set_status(i18n.t("installing", version=version))
        self.set_busy(True, with_progress=True)
        callback = {
            "setStatus": lambda text: GLib.idle_add(self.bar.set_status, text),
            "setProgress": lambda value: GLib.idle_add(
                self.bar.set_progress, value, self.progress_max
            ),
            "setMax": self._set_progress_max,
        }
        run_async(
            lambda: self.service.install(
                profile, version, loader, loader_version, callback
            ),
            self._installed,
        )

    def _set_progress_max(self, maximum: int) -> None:
        """Store the progress maximum from the install callback."""
        GLib.idle_add(setattr, self, "progress_max", max(maximum, 1))

    def _installed(
        self, install_id: str | None, error: Exception | None
    ) -> None:
        """Report the install result."""
        if error:
            self.bar.set_status(i18n.t("error", message=error))
            self.toast(i18n.t("installation_failed", error=error))
            self.set_busy(False)
            return
        self.on_installed(install_id or "")
        self.bar.set_status(f"{install_id} {i18n.cfg.installed_suffix}")
        self.toast(f"{install_id} {i18n.cfg.installed_suffix}")
        self.set_busy(False)

    def play(self, profile: str, install_id: str, user: dict) -> None:
        """Launch the selected instance."""
        self.bar.set_status(i18n.t("running", install_id=install_id))
        self.set_busy(True)
        run_async(
            lambda: self.service.launch(profile, install_id, user),
            self._played,
        )

    def _played(self, _result, error: Exception | None) -> None:
        """Report the launch result."""
        if error:
            self.bar.set_status(i18n.t("error", message=error))
            self.toast(i18n.t("launch_failed", error=error))
        else:
            self.bar.set_status(i18n.cfg.minecraft_closed)
        self.set_busy(False)
