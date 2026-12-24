"""Runtime hook that configures bundled GTK resources on Windows."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path


def _materialized(
    template: Path, replacements: dict[str, str], directory: Path
) -> Path:
    """Write a resolved copy of a bundled template into a temp directory."""
    target = directory / template.name
    if template.exists():
        text = template.read_text(encoding="utf-8")
        for source, value in replacements.items():
            text = text.replace(source, value)
        target.write_text(text, encoding="utf-8")
    return target


def _configure() -> None:
    """Point GTK at bundled typelibs, icons, fonts and image loaders."""
    base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    temp = Path(tempfile.mkdtemp(prefix="lumintoml-"))
    os.environ["GI_TYPELIB_PATH"] = str(base / "gi_typelibs")
    existing = os.environ.get("XDG_DATA_DIRS")
    os.environ["XDG_DATA_DIRS"] = os.pathsep.join(
        part for part in (str(base), existing) if part
    )
    base_path = base.as_posix()
    caches = list((base / "lib" / "gdk-pixbuf-2.0").glob("**/loaders.cache"))
    if caches:
        cache = _materialized(caches[0], {"@BASE@": base_path}, temp)
        if cache.exists():
            os.environ["GDK_PIXBUF_MODULE_FILE"] = str(cache)
    fonts_template = base / "etc" / "fonts" / "fonts.conf"
    if fonts_template.exists():
        cache_dir = temp / "fontconfig"
        cache_dir.mkdir(parents=True, exist_ok=True)
        windir = Path(os.environ.get("WINDIR", "C:/Windows"))
        fonts = _materialized(
            fonts_template,
            {
                "@BASE@": base_path,
                "@CACHE@": cache_dir.as_posix(),
                "@WINDIR@": (windir / "Fonts").as_posix(),
            },
            temp,
        )
        os.environ["FONTCONFIG_FILE"] = str(fonts)
    schemas = base / "share" / "glib-2.0" / "schemas"
    if schemas.exists():
        os.environ["GSETTINGS_SCHEMA_DIR"] = str(schemas)


_configure()
