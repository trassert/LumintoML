import sys
import threading
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

import subprocess

import minecraft_launcher_lib
from gi.repository import Adw, GLib, Gtk

from modules.config import cfg


class MinecraftService:
    """Service for installing and launching Minecraft versions."""

    def __init__(self, minecraft_directory: Path):
        """Initialize the service with a Minecraft directory."""
        self.minecraft_directory = minecraft_directory

    def get_release_versions(self) -> list[str]:
        """Return a list of release version IDs, newest first."""
        versions = minecraft_launcher_lib.utils.get_version_list()
        releases = [v for v in versions if v["type"] == "release"]
        releases.sort(key=lambda v: v["releaseTime"], reverse=True)
        return [v["id"] for v in releases]

    def install_version(self, profile: str, version: str, callback: dict) -> None:
        """Install the specified version into the profile directory."""
        directory = self.directory_for(profile)
        directory.mkdir(parents=True, exist_ok=True)
        minecraft_launcher_lib.install.install_minecraft_version(
            version, str(directory), callback=callback
        )

    def directory_for(self, profile: str) -> Path:
        """Return the installation directory for a profile."""
        return self.minecraft_directory / profile

    def launch_version(self, profile: str, version: str, username: str) -> None:
        """Launch the specified version with the given username."""
        options = {
            "username": username,
            "uuid": "00000000-0000-0000-0000-000000000000",
            "token": "0",
        }
        directory = self.directory_for(profile)
        command = minecraft_launcher_lib.command.get_minecraft_command(
            version, str(directory), options
        )
        subprocess.run(command, check=False, cwd=directory)


class LauncherWindow(Adw.ApplicationWindow):
    """Main application window for the Minecraft launcher."""

    def __init__(self, service: MinecraftService, *args, **kwargs):
        """Initialize the window with the given Minecraft service."""
        super().__init__(*args, **kwargs)
        self.service = service
        self._progress_max = 1

        self.set_default_size(500, 400)
        self.set_title("Minecraft Launcher")

        header = Adw.HeaderBar()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.append(header)

        self.version_dropdown = Gtk.DropDown.new_from_strings(
            service.get_release_versions()
        )
        box.append(self.version_dropdown)

        self.profile_dropdown = Gtk.DropDown.new_from_strings(cfg.profiles)
        box.append(self.profile_dropdown)

        button_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.install_button = Gtk.Button(label="Install")
        self.launch_button = Gtk.Button(label="Launch")
        button_box.append(self.install_button)
        button_box.append(self.launch_button)
        box.append(button_box)

        self.progress_bar = Gtk.ProgressBar()
        self.progress_bar.set_show_text(True)
        box.append(self.progress_bar)

        self.status_label = Gtk.Label(label="Ready")
        box.append(self.status_label)

        self.install_button.connect("clicked", self.on_install_clicked)
        self.launch_button.connect("clicked", self.on_launch_clicked)

        self.set_content(box)

    def on_install_clicked(self, button: Gtk.Button) -> None:
        """Handle install button click."""
        version = self.get_selected_version()
        profile = self.get_selected_profile()
        if not version or not profile:
            return
        self._set_buttons_sensitive(False)
        threading.Thread(
            target=self._install_version, args=(profile, version,), daemon=True
        ).start()

    def _install_version(self, profile: str, version: str) -> None:
        """Install the version in a background thread."""

        def set_status(text: str) -> None:
            GLib.idle_add(self.status_label.set_text, text)

        def set_progress(progress: int) -> None:
            GLib.idle_add(self._update_progress, progress)

        def set_max(max_value: int) -> None:
            GLib.idle_add(self._set_progress_max, max_value)

        callback = {
            "setStatus": set_status,
            "setProgress": set_progress,
            "setMax": set_max,
        }
        try:
            self.service.install_version(profile, version, callback)
            GLib.idle_add(self.status_label.set_text, "Installation complete")
        except Exception as exc:
            GLib.idle_add(self.status_label.set_text, f"Error: {exc}")
        finally:
            GLib.idle_add(self._set_buttons_sensitive, True)

    def on_launch_clicked(self, button: Gtk.Button) -> None:
        """Handle launch button click."""
        version = self.get_selected_version()
        profile = self.get_selected_profile()
        if not version or not profile:
            return
        self._set_buttons_sensitive(False)
        threading.Thread(
            target=self._launch_version, args=(profile, version,), daemon=True
        ).start()

    def _launch_version(self, profile: str, version: str) -> None:
        """Launch the version in a background thread."""
        username = cfg.get("username") or "Player"
        try:
            self.service.launch_version(profile, version, username)
            GLib.idle_add(self.status_label.set_text, "Minecraft launched")
        except Exception as exc:
            GLib.idle_add(self.status_label.set_text, f"Error: {exc}")
        finally:
            GLib.idle_add(self._set_buttons_sensitive, True)

    def _update_progress(self, progress: int) -> None:
        """Update the progress bar fraction."""
        if self._progress_max > 0:
            self.progress_bar.set_fraction(progress / self._progress_max)

    def _set_progress_max(self, max_value: int) -> None:
        """Set the maximum progress value."""
        self._progress_max = max_value
        self.progress_bar.set_fraction(0.0)

    def _set_buttons_sensitive(self, sensitive: bool) -> None:
        """Enable or disable action buttons."""
        self.install_button.set_sensitive(sensitive)
        self.launch_button.set_sensitive(sensitive)

    def get_selected_version(self) -> str | None:
        """Return the currently selected version ID."""
        selected = self.version_dropdown.get_selected()
        if selected == Gtk.INVALID_LIST_POSITION:
            return None
        model = self.version_dropdown.get_model()
        return model.get_string(selected)

    def get_selected_profile(self) -> str | None:
        """Return the currently selected profile name."""
        selected = self.profile_dropdown.get_selected()
        if selected == Gtk.INVALID_LIST_POSITION:
            return None
        return self.profile_dropdown.get_model().get_string(selected)


class LauncherApp(Adw.Application):
    """Main application class."""

    def __init__(self, **kwargs):
        """Initialize the application."""
        super().__init__(**kwargs)
        self.connect("activate", self.on_activate)

    def on_activate(self, app: Adw.Application) -> None:
        """Create and show the main window."""
        configured_dir = cfg.get("minecraft_directory")
        if configured_dir:
            mc_dir = Path(configured_dir)
        else:
            mc_dir = Path(
                minecraft_launcher_lib.utils.get_minecraft_directory()
            )
        service = MinecraftService(mc_dir)
        win = LauncherWindow(service, application=app)
        win.present()


if __name__ == "__main__":
    app = LauncherApp(application_id="com.example.MinecraftLauncher")
    app.run(sys.argv)