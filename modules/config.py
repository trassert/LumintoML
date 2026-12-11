"""Application constants and user configuration."""

from pathlib import Path

from sycm import ConfigManager

cfg = ConfigManager("config.yml", defaults=Path("defaults") / "config.yml")
