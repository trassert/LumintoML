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
        content = self.entry()
        try:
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
        if AppInfo().source == "deb":
            executable = config.cfg.app.command
            icon = config.cfg.app.id
            path = None
        else:
            executable = (
                f"{self.executable} "
                f"{(self.repo / config.cfg.files.entry).resolve()}"
            )
            icon = (self.repo / config.cfg.files.launcher_icon).resolve()
            path = self.repo
        lines = [
            "[Desktop Entry]",
            "Type=Application",
            f"Name={config.cfg.app.name}",
            f"Exec={executable}",
        ]
        if path:
            lines.append(f"Path={path}")
        lines.extend(
            [
                f"Icon={icon}",
                "Terminal=false",
                "Categories=Game;",
            ]
        )
        return "\n".join(lines) + "\n"
