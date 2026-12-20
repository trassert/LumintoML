"""Builds a Windows bundle with PyInstaller and a GTK4 runtime."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from packaging.common import installed_config, read_metadata

GI_MODULES = [
    "Gtk",
    "Gdk",
    "GdkPixbuf",
    "Gio",
    "GLib",
    "GObject",
    "Pango",
    "Adw",
]


class WindowsPackageBuilder:
    """Generates a PyInstaller spec and builds an onedir Windows bundle."""

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = root_dir.resolve()
        self.dist_dir = self.root_dir / "dist"
        self.output_dir = self.dist_dir / "windows"
        self.build_dir = self.dist_dir / "windows_build"
        self.metadata = read_metadata(self.root_dir)
        self.name = self.metadata["app_name"]

    def _prepare_config(self) -> None:
        """Write the packaged config with the version filled in."""
        self.build_dir.mkdir(parents=True, exist_ok=True)
        (self.build_dir / "config.yml").write_text(
            installed_config(
                self.root_dir / "defaults" / "config.yml",
                self.metadata["version"],
            ),
            encoding="utf-8",
        )

    def _runtime_datas(self) -> list[tuple[str, str]]:
        """Return GTK4 typelib and icon theme data from the MSYS2 prefix."""
        if sys.platform != "win32":
            return []
        prefix = Path(sys.prefix)
        datas = []
        girepo = prefix / "lib" / "girepository-1.0"
        for name in (
            "Gtk-4.0",
            "Gdk-4.0",
            "Gsk-4.0",
            "GdkWin32-4.0",
            "Graphene-1.0",
        ):
            path = girepo / f"{name}.typelib"
            if path.exists():
                datas.append((str(path), "gi_typelibs"))
        for theme in ("Adwaita", "hicolor"):
            path = prefix / "share" / "icons" / theme
            if path.exists():
                datas.append((str(path), f"share/icons/{theme}"))
        return datas

    def _datas(self) -> list[tuple[str, str]]:
        """Return (source, target) data pairs bundled into the app root."""
        datas = [
            (str(self.root_dir / name), name)
            for name in ("defaults", "i18n", "ico")
        ]
        datas.append((str(self.build_dir / "config.yml"), "."))
        datas.extend(self._runtime_datas())
        return datas

    def _icon(self) -> str | None:
        """Return the Windows icon path when present."""
        icon = self.root_dir / "ico" / "x256.ico"
        return str(icon) if icon.exists() else None

    def _spec_content(self) -> str:
        """Return the PyInstaller spec text for the bundle."""
        hidden = [f"gi.repository.{module}" for module in GI_MODULES]
        icon = self._icon()
        icon_line = f"    icon={icon!r},\n" if icon else ""
        return (
            "from pathlib import Path\n"
            "from PyInstaller.utils.hooks import collect_submodules\n\n"
            f"root = Path({str(self.root_dir)!r})\n"
            f"datas = {self._datas()!r}\n"
            "hiddenimports = (\n"
            f"    {hidden!r}\n"
            '+    collect_submodules("minecraft_launcher_lib")\n'
            '+    collect_submodules("sycm")\n'
            ")\n\n"
            "a = Analysis(\n"
            '    [str(root / "main.py")],\n'
            "    pathex=[str(root)],\n"
            "    binaries=[],\n"
            "    datas=datas,\n"
            "    hiddenimports=hiddenimports,\n"
            "    hookspath=[],\n"
            "    runtime_hooks=[],\n"
            "    excludes=[],\n"
            "    noarchive=False,\n"
            ")\n"
            "pyz = PYZ(a.pure)\n"
            "exe = EXE(\n"
            "    pyz,\n"
            "    a.scripts,\n"
            "    [],\n"
            "    exclude_binaries=True,\n"
            f"    name={self.name!r},\n"
            "    debug=False,\n"
            "    bootloader_ignore_signals=False,\n"
            "    strip=False,\n"
            "    upx=False,\n"
            "    console=False,\n" + icon_line + ")\n"
            "coll = COLLECT(\n"
            "    exe,\n"
            "    a.binaries,\n"
            "    a.datas,\n"
            "    strip=False,\n"
            "    upx=False,\n"
            f"    name={self.name!r},\n"
            ")\n"
        )

    def _build(self, spec: Path) -> None:
        """Run PyInstaller against the generated spec file."""
        command = [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            "--distpath",
            str(self.output_dir),
            "--workpath",
            str(self.build_dir / "work"),
            str(spec),
        ]
        subprocess.run(command, check=True, cwd=self.build_dir)

    def _archive(self) -> Path:
        """Zip the onedir bundle for distribution."""
        base = (
            self.dist_dir / f"{self.metadata['app_name'].lower()}-"
            f"{self.metadata['version']}-windows-x64"
        )
        shutil.make_archive(
            str(base),
            "zip",
            root_dir=self.output_dir,
            base_dir=self.name,
        )
        return Path(f"{base}.zip")

    def build(self) -> Path:
        """Assemble the config, run PyInstaller and zip the result."""
        self._prepare_config()
        spec = self.build_dir / "LumintoML.spec"
        spec.write_text(self._spec_content(), encoding="utf-8")
        self._build(spec)
        archive = self._archive()
        shutil.rmtree(self.build_dir)
        return archive


def main() -> int:
    """Build the Windows bundle when run on Windows."""
    if sys.platform != "win32":
        print("Windows build must run on Windows (see CI job).")
        return 1
    builder = WindowsPackageBuilder(Path(__file__).resolve().parents[2])
    output = builder.build()
    print(f"Built Windows bundle: {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
