"""Minecraft launcher — GTK4 / libadwaita frontend."""

from modules.config import APP_ID
from modules.window import LauncherApp

if __name__ == "__main__":
    LauncherApp(application_id=APP_ID).run()
