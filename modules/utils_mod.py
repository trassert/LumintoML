"""Mod metadata extraction utilities."""

from __future__ import annotations

import json
import re
import zipfile
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

_COLOR_RE = re.compile(r"§.")


def _clean_description(desc: object) -> str:
    """Normalize a pack.mcmeta description into a display string."""
    if isinstance(desc, dict):
        desc = desc.get("fallback", "")
    if not isinstance(desc, str):
        return ""
    desc = _COLOR_RE.sub("", desc)
    for line in desc.splitlines():
        if line.strip():
            return line.strip()
    return ""


def extract_mod_metadata(p: Path) -> tuple[str, bytes | None]:
    """Return mod title and icon bytes."""
    name = p.stem.translate(str.maketrans("-_", "  ")).title()
    try:
        with zipfile.ZipFile(p) as z:
            meta = json.loads(z.read("fabric.mod.json"))
            name = meta.get("name", name)
            icon = meta.get("icon") or ""
            if isinstance(icon, dict):
                icon = icon[max(icon, key=int)]
            return name, z.read(icon.lstrip("/")) if icon else None
    except Exception:
        return name, None


def extract_resourcepack_metadata(p: Path) -> tuple[str, bytes | None]:
    """Return resource pack title and icon bytes."""
    name = p.stem.translate(str.maketrans("-_", "  ")).title()
    try:
        with zipfile.ZipFile(p) as z:
            meta = json.loads(z.read("pack.mcmeta"))
            desc = _clean_description(
                meta.get("pack", {}).get("description", "")
            )
            if desc:
                name = desc
            icon_data = None
            if "pack.png" in z.namelist():
                icon_data = z.read("pack.png")
            return name, icon_data
    except Exception:
        return name, None
