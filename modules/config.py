"""Configuration access rooted at the project directory."""

from pathlib import Path

from sycm import ConfigManager

ROOT = Path(__file__).resolve().parent.parent

cfg = ConfigManager(
    ROOT / "config.yml",
    defaults=ROOT / "defaults" / "config.yml",
    encoding="utf-8",
)
