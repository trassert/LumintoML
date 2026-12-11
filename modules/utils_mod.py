"""Mod metadata extraction utilities."""

from __future__ import annotations

import json
import zipfile
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path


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
