"""Minecraft launcher — GTK4 / libadwaita frontend."""

from modules import config
from modules.window import LauncherApp

if __name__ == "__main__":
    LauncherApp(application_id=config.cfg.app.id).run()
