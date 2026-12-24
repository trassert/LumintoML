"""Shared metadata and desktop entry helpers for packaging."""

from __future__ import annotations

import tomllib
from typing import TYPE_CHECKING

import yaml

if TYPE_CHECKING:
    from pathlib import Path


def read_metadata(root: Path) -> dict[str, str]:
    """Read application metadata from pyproject.toml and the default config."""
    project = tomllib.loads(
        (root / "pyproject.toml").read_text(encoding="utf-8")
    )["project"]
    defaults = yaml.safe_load(
        (root / "defaults" / "config.yml").read_text(encoding="utf-8")
    )
    app = defaults["app"]
    author = (project.get("authors") or [{}])[0]
    return {
        "app_id": app["id"],
        "app_name": app["name"],
        "applications_dir": defaults["files"]["applications_dir"],
        "command": app["command"],
        "version": project["version"],
        "description": project["description"],
        "maintainer": f"{author.get('name', '')} <{author.get('email', '')}>",
        "windows_marker": defaults["distribution"]["windows_marker"],
        "windows_marker_section": defaults["distribution"][
            "windows_marker_section"
        ],
        "windows_marker_key": defaults["distribution"]["windows_marker_key"],
        "windows_marker_value": defaults["distribution"][
            "windows_marker_value"
        ],
    }


def installed_config(defaults: Path, version: str) -> str:
    """Return the default config with the packaged version filled in."""
    data = yaml.safe_load(defaults.read_text(encoding="utf-8"))
    data["app"]["version"] = version
    return yaml.safe_dump(data, allow_unicode=True, sort_keys=False)


def desktop_entry(
    *,
    name: str,
    exec_path: str,
    icon: str,
    comment: str,
    path: str | None = None,
) -> str:
    """Return a desktop entry file body."""
    lines = [
        "[Desktop Entry]",
        "Type=Application",
        f"Name={name}",
        f"Exec={exec_path}",
        f"Icon={icon}",
    ]
    if path:
        lines.append(f"Path={path}")
    lines.extend([f"Comment={comment}", "Terminal=false", "Categories=Game;"])
    return "\n".join(lines) + "\n"
