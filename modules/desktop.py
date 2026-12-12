"""Install a user-level desktop entry so the taskbar shows the launcher name and icon."""

from pathlib import Path

from . import config


class DesktopEntry:
    """Write the launcher's .desktop entry into the user applications directory."""

    def __init__(self, repo: Path, executable: Path):
        self.repo = repo
        self.executable = executable

    def install(self) -> None:
        target = (
            Path.home()
            / ".local/share/applications"
            / f"{config.cfg.app.id}.desktop"
        )
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(self.entry(), encoding="utf-8")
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
        ]
        return "\n".join(lines) + "\n"
