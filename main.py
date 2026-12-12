"""Minecraft launcher — GTK4 / libadwaita frontend."""

import sys
from pathlib import Path

from modules import config
from modules.desktop import DesktopEntry
from modules.window import LauncherApp

if __name__ == "__main__":
    DesktopEntry(config.ROOT, Path(sys.executable)).install()
    LauncherApp(application_id=config.cfg.app.id).run()
