"""Builds a Windows bundle with PyInstaller, GTK4 and an Inno Setup installer."""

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

FONTCONFIG_TEMPLATE = """<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "fonts.dtd">
<fontconfig>
  <dir>@BASE@/share/fonts</dir>
  <dir>@WINDIR@</dir>
  <cachedir>@CACHE@</cachedir>
</fontconfig>
"""


class WindowsPackageBuilder:
    """Builds a Windows bundle and installer."""

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = root_dir.resolve()
        self.dist_dir = self.root_dir / "dist"
        self.output_dir = self.dist_dir / "windows"
        self.build_dir = self.dist_dir / "windows_build"
        self.metadata = read_metadata(self.root_dir)
        self.name = self.metadata["app_name"]
        self.exe_name = f"{self.name}.exe"

    def _prepare_config(self) -> None:
        """Write the packaged config and fontconfig template."""
        (self.build_dir / "etc" / "fonts").mkdir(parents=True, exist_ok=True)
        (self.build_dir / "config.yml").write_text(
            installed_config(
                self.root_dir / "defaults" / "config.yml",
                self.metadata["version"],
            ),
            encoding="utf-8",
        )
        (self.build_dir / "etc" / "fonts" / "fonts.conf").write_text(
            FONTCONFIG_TEMPLATE, encoding="utf-8"
        )

    def _prefix_forms(self, prefix: Path) -> set[str]:
        """Return the build prefix in the path spellings found in caches."""
        raw = str(prefix)
        return {raw, raw.replace("\\", "/"), raw.replace("/", "\\")}

    def _gdk_pixbuf_loaders(self, prefix: Path) -> list[tuple[str, str]]:
        """Bundle gdk-pixbuf loader libraries with their dependencies."""
        root = prefix / "lib" / "gdk-pixbuf-2.0"
        if not root.exists():
            return []
        return [
            (str(path), path.relative_to(prefix).parent.as_posix())
            for path in sorted(root.glob("**/loaders/*.dll"))
        ]

    def _gdk_pixbuf_cache(self, prefix: Path) -> list[tuple[str, str]]:
        """Bundle a gdk-pixbuf loaders cache with a neutral build prefix."""
        root = prefix / "lib" / "gdk-pixbuf-2.0"
        caches = sorted(root.glob("**/loaders.cache"))
        if not caches:
            return []
        cache = caches[0]
        content = cache.read_text(encoding="utf-8")
        for form in self._prefix_forms(prefix):
            content = content.replace(form, "@BASE@")
        generated = self.build_dir / "gdk_pixbuf" / cache.name
        generated.parent.mkdir(parents=True, exist_ok=True)
        generated.write_text(content, encoding="utf-8")
        return [(str(generated), cache.relative_to(prefix).parent.as_posix())]

    def _binaries(self) -> list[tuple[str, str]]:
        """Return native runtime binaries bundled into the app."""
        if sys.platform != "win32":
            return []
        return self._gdk_pixbuf_loaders(Path(sys.prefix))

    def _runtime_datas(self) -> list[tuple[str, str]]:
        """Return GTK typelibs, icons, image loaders, fonts and schemas."""
        if sys.platform != "win32":
            return []
        prefix = Path(sys.prefix)
        girepo = prefix / "lib" / "girepository-1.0"
        datas = [
            (str(path), "gi_typelibs")
            for path in sorted(girepo.glob("*.typelib"))
        ]
        for theme in ("Adwaita", "hicolor"):
            path = prefix / "share" / "icons" / theme
            if path.exists():
                datas.append((str(path), f"share/icons/{theme}"))
        datas.extend(self._gdk_pixbuf_cache(prefix))
        for directory in ("share/fonts", "share/glib-2.0/schemas"):
            path = prefix / directory
            if path.exists():
                datas.append((str(path), directory))
        datas.append(
            (str(self.build_dir / "etc" / "fonts" / "fonts.conf"), "etc/fonts")
        )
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
        """Return the PyInstaller spec text for the onedir bundle."""
        hidden = [f"gi.repository.{module}" for module in GI_MODULES]
        icon = self._icon()
        icon_line = f"    icon={icon!r},\n" if icon else ""
        hook = str(self.root_dir / "packaging" / "windows" / "runtime_hook.py")
        return (
            "from pathlib import Path\n"
            "from PyInstaller.utils.hooks import collect_submodules\n\n"
            f"root = Path({str(self.root_dir)!r})\n"
            f"datas = {self._datas()!r}\n"
            f"binaries = {self._binaries()!r}\n"
            "hiddenimports = (\n"
            f"    {hidden!r}\n"
            '+    collect_submodules("minecraft_launcher_lib")\n'
            '+    collect_submodules("sycm")\n'
            ")\n\n"
            "a = Analysis(\n"
            '    [str(root / "main.py")],\n'
            "    pathex=[str(root)],\n"
            "    binaries=binaries,\n"
            "    datas=datas,\n"
            "    hiddenimports=hiddenimports,\n"
            "    hookspath=[],\n"
            f"    runtime_hooks=[{hook!r}],\n"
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

    def _base_name(self) -> str:
        """Return the shared artifact name prefix."""
        return (
            f"{self.metadata['app_name'].lower()}-"
            f"{self.metadata['version']}-windows-x64"
        )

    def _portable_zip(self) -> Path:
        """Zip the onedir bundle for portable use."""
        base = self.dist_dir / self._base_name()
        shutil.make_archive(
            str(base),
            "zip",
            root_dir=self.output_dir,
            base_dir=self.name,
        )
        return Path(f"{base}.zip")

    def _iscc(self) -> str:
        """Locate the Inno Setup compiler."""
        candidates = [
            shutil.which("iscc"),
            shutil.which("ISCC"),
            r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
            r"C:\Program Files\Inno Setup 6\ISCC.exe",
        ]
        for candidate in candidates:
            if candidate and Path(candidate).is_file():
                return candidate
        msg = "Inno Setup (ISCC.exe) was not found"
        raise FileNotFoundError(msg)

    def _installer_script(self) -> Path:
        """Generate the Inno Setup script for the onedir bundle."""
        app_id = self.metadata["app_id"]
        script = self.build_dir / "installer.iss"
        icon = self._icon()
        icon_line = f'SetupIconFile="{icon}"' if icon else ""
        lines = [
            "[Setup]",
            "AppId={" + "{" + app_id + "}",
            f"AppName={self.name}",
            f"AppVersion={self.metadata['version']}",
            f"AppPublisher={self.metadata['maintainer']}",
            f"AppComments={self.metadata['description']}",
            f"DefaultDirName={{autopf}}\\{self.name}",
            f"DefaultGroupName={self.name}",
            "DisableProgramGroupPage=yes",
            f"UninstallDisplayIcon={{app}}\\{self.exe_name}",
            f'OutputDir="{self.dist_dir}"',
            f"OutputBaseFilename={self._base_name()}-setup",
            "Compression=lzma2",
            "SolidCompression=yes",
            "ArchitecturesAllowed=x64compatible",
            "ArchitecturesInstallIn64BitMode=x64compatible",
            "PrivilegesRequired=admin",
            "WizardStyle=modern",
            icon_line,
            "[Languages]",
            'Name: "english"; MessagesFile: "compiler:Default.isl"',
            'Name: "russian"; MessagesFile: "compiler:Languages\\Russian.isl"',
            "[Tasks]",
            (
                'Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; '
                'GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked'
            ),
            "[Files]",
            (
                f'Source: "{self.output_dir / self.name}\\*"; '
                r'DestDir: "{app}"; Flags: ignoreversion recursesubdirs '
                "createallsubdirs"
            ),
            "[Icons]",
            (
                f'Name: "{{group}}\\{self.name}"; '
                f'Filename: "{{app}}\\{self.exe_name}"'
            ),
            (
                f'Name: "{{group}}\\{{cm:UninstallProgram,{self.name}}}"; '
                'Filename: "{uninstallexe}"'
            ),
            (
                f'Name: "{{autodesktop}}\\{self.name}"; '
                f'Filename: "{{app}}\\{self.exe_name}"; Tasks: desktopicon'
            ),
            "[INI]",
            (
                f'Filename: "{{app}}\\{self.metadata["windows_marker"]}"; '
                f'Section: "{self.metadata["windows_marker_section"]}"; '
                f'Key: "{self.metadata["windows_marker_key"]}"; '
                f'String: "{self.metadata["windows_marker_value"]}"'
            ),
            "[Run]",
            (
                f'Filename: "{{app}}\\{self.exe_name}"; '
                f'Description: "{{cm:LaunchProgram,{self.name}}}"; '
                "Flags: nowait postinstall skipifsilent"
            ),
        ]
        script.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return script

    def _installer(self) -> Path:
        """Compile the Inno Setup installer."""
        script = self._installer_script()
        subprocess.run(
            [self._iscc(), str(script)], check=True, cwd=self.build_dir
        )
        return self.dist_dir / f"{self._base_name()}-setup.exe"

    def build(self) -> tuple[Path, Path]:
        """Assemble the config, build the bundle and installer."""
        self._prepare_config()
        spec = self.build_dir / "LumintoML.spec"
        spec.write_text(self._spec_content(), encoding="utf-8")
        self._build(spec)
        portable = self._portable_zip()
        installer = self._installer()
        shutil.rmtree(self.build_dir)
        shutil.rmtree(self.output_dir)
        return installer, portable


def main() -> int:
    """Build the Windows bundle when run on Windows."""
    if sys.platform != "win32":
        print("Windows build must run on Windows (see CI job).")
        return 1
    builder = WindowsPackageBuilder(Path(__file__).resolve().parents[2])
    installer, portable = builder.build()
    print(f"Built Windows installer: {installer}")
    print(f"Built Windows portable archive: {portable}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
