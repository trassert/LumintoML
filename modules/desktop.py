"""Install a user-level desktop entry so the taskbar shows the launcher name and icon."""

from pathlib import Path

from . import config
from .app_info import AppInfo


class DesktopEntry:
    """Write the launcher's .desktop entry into the user applications directory."""

    def __init__(self, repo: Path, executable: Path):
        self.repo = repo
        self.executable = executable

    def install(self) -> None:
        """Write the desktop entry unless it is already up to date."""
        target = (
            Path.home()
            / config.cfg.files.applications_dir
            / f"{config.cfg.app.id}.desktop"
        )
        try:
            if AppInfo().source == "deb":
                target.unlink(missing_ok=True)
                return
            content = self.entry()
            if (
                target.exists()
                and target.read_text(encoding="utf-8") == content
            ):
                return
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        except OSError:
            pass

    def entry(self) -> str:
        icon = (self.repo / config.cfg.files.launcher_icon).resolve()
        main = (self.repo / config.cfg.files.entry).resolve()
        lines = [
            "[Desktop Entry]",
            "Type=Application",
            f"Name={config.cfg.app.name}",
            f"Exec={self.executable} {main}",
            f"Path={self.repo}",
            f"Icon={icon}",
            "Terminal=false",
            "Categories=Game;",
            f"X-{config.cfg.app.id}-Managed=true",
        ]
        return "\n".join(lines) + "\n"
