"""Mod and resource pack metadata extraction."""

from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path

from modules import config

_COLOR_RE = re.compile(config.cfg.minecraft.metadata.color_code_pattern)
_ERRORS = (OSError, KeyError, ValueError, zipfile.BadZipFile)


def _clean_description(desc: object) -> str:
    """Normalize a pack.mcmeta description into a display string."""
    if isinstance(desc, dict):
        desc = desc.get(config.cfg.minecraft.metadata.description_fallback, "")
    if not isinstance(desc, str):
        return ""
    desc = _COLOR_RE.sub("", desc)
    for line in desc.splitlines():
        if line.strip():
            return line.strip()
    return ""


def _display_name(path: Path) -> str:
    """Return a human-readable fallback name for a content file."""
    filename = path.name.removesuffix(config.cfg.files.disabled_ext)
    return Path(filename).stem.translate(str.maketrans("-_", "  ")).title()


def _resolve_icon_path(icon: object, archive: zipfile.ZipFile) -> bytes | None:
    """Resolve an icon path from metadata, handling dict/string/none cases."""
    if isinstance(icon, dict):
        try:
            key = max(icon, key=int)
        except (ValueError, TypeError):
            key = next(iter(icon))
        icon_path = icon[key]
    elif isinstance(icon, str):
        icon_path = icon
    else:
        return None

    icon_path = icon_path.lstrip("/")
    if not icon_path:
        return None
    try:
        return archive.read(icon_path)
    except KeyError:
        return None


def extract_mod_metadata(path: Path) -> tuple[str, bytes | None]:
    """Return mod title and icon bytes."""
    name = _display_name(path)
    metadata = config.cfg.minecraft.metadata
    try:
        with zipfile.ZipFile(path) as archive:
            meta = json.loads(archive.read(metadata.fabric_mod))
            return meta.get(metadata.name_key, name), _resolve_icon_path(
                meta.get(metadata.icon_key), archive
            )
    except _ERRORS:
        return name, None


def extract_resourcepack_metadata(path: Path) -> tuple[str, bytes | None]:
    """Return resource pack title and icon bytes."""
    name = _display_name(path)
    metadata = config.cfg.minecraft.metadata
    try:
        with zipfile.ZipFile(path) as archive:
            meta = json.loads(archive.read(metadata.resourcepack))
            description = _clean_description(
                meta.get(metadata.pack_key, {}).get(
                    metadata.description_key, ""
                )
            )
            icon_name = metadata.resourcepack_icon
            icon = (
                archive.read(icon_name)
                if icon_name in archive.namelist()
                else None
            )
            return description or name, icon
    except _ERRORS:
        return name, None
