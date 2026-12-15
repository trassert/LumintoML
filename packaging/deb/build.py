import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from packaging.common import (
    desktop_entry,
    installed_config,
    read_metadata,
)


class DebPackageBuilder:
    """Builds a Debian package (.deb) for the application."""

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = root_dir.resolve()
        self.dist_dir = self.root_dir / "dist"
        self.build_dir = self.dist_dir / "deb_build"
        self.metadata = read_metadata(self.root_dir)
        self.pkg_name = self.metadata["app_name"].lower()
        self.app_id = self.metadata["app_id"]
        self.version = self.metadata["version"]
        self.share_dir = self.build_dir / "usr" / "share" / self.pkg_name

    def _prepare_dirs(self) -> None:
        """Creates the directory structure for Debian packaging."""
        if self.build_dir.exists():
            shutil.rmtree(self.build_dir)

        (self.build_dir / "DEBIAN").mkdir(parents=True, exist_ok=True)
        (self.build_dir / "usr" / "bin").mkdir(parents=True, exist_ok=True)
        self.share_dir.mkdir(parents=True, exist_ok=True)

        icons_512 = (
            self.build_dir
            / "usr"
            / "share"
            / "icons"
            / "hicolor"
            / "512x512"
            / "apps"
        )
        icons_64 = (
            self.build_dir
            / "usr"
            / "share"
            / "icons"
            / "hicolor"
            / "64x64"
            / "apps"
        )
        apps_dir = self.build_dir / "usr" / "share" / "applications"

        icons_512.mkdir(parents=True, exist_ok=True)
        icons_64.mkdir(parents=True, exist_ok=True)
        apps_dir.mkdir(parents=True, exist_ok=True)

    def _copy_app_files(self) -> None:
        """Copies application source files into the package share directory."""
        ignore_pyc = shutil.ignore_patterns("__pycache__", "*.pyc")
        shutil.copy2(self.root_dir / "main.py", self.share_dir / "main.py")
        shutil.copytree(
            self.root_dir / "modules",
            self.share_dir / "modules",
            dirs_exist_ok=True,
            ignore=ignore_pyc,
        )
        shutil.copytree(
            self.root_dir / "defaults",
            self.share_dir / "defaults",
            dirs_exist_ok=True,
            ignore=ignore_pyc,
        )
        shutil.copytree(
            self.root_dir / "i18n",
            self.share_dir / "i18n",
            dirs_exist_ok=True,
            ignore=ignore_pyc,
        )
        shutil.copytree(
            self.root_dir / "ico",
            self.share_dir / "ico",
            dirs_exist_ok=True,
            ignore=ignore_pyc,
        )
        (self.share_dir / "config.yml").write_text(
            installed_config(
                self.root_dir / "defaults" / "config.yml", self.version
            ),
            encoding="utf-8",
        )

    def _vendor_dependencies(self) -> None:
        """Vendors non-system python packages using pip."""
        vendor_dir = self.share_dir / "vendor"
        vendor_dir.mkdir(parents=True, exist_ok=True)

        cmd = [
            "python3",
            "-m",
            "pip",
            "install",
            "--no-deps",
            "--target",
            str(vendor_dir),
            "sycm",
            "minecraft-launcher-lib",
        ]
        subprocess.run(cmd, check=True)

    def _create_wrapper(self) -> None:
        """Creates executable wrapper scripts in /usr/bin."""
        bin_script = self.build_dir / "usr" / "bin" / self.pkg_name
        script_content = (
            "#!/bin/sh\n"
            f"cd /usr/share/{self.pkg_name}\n"
            f'export PYTHONPATH="/usr/share/{self.pkg_name}/vendor:${{PYTHONPATH}}"\n'
            'exec python3 main.py "$@"\n'
        )
        bin_script.write_text(script_content, encoding="utf-8")
        bin_script.chmod(0o755)

        alt_bin = self.build_dir / "usr" / "bin" / self.metadata["command"]
        if alt_bin.name != self.pkg_name and not alt_bin.exists():
            alt_bin.write_text(script_content, encoding="utf-8")
            alt_bin.chmod(0o755)

    def _create_desktop_entry(self) -> None:
        """Creates the desktop application shortcut file."""
        desktop_file = (
            self.build_dir
            / "usr"
            / "share"
            / "applications"
            / f"{self.app_id}.desktop"
        )
        desktop_file.write_text(
            desktop_entry(
                name=self.metadata["app_name"],
                exec_path=f"/usr/bin/{self.pkg_name}",
                icon=self.app_id,
                comment=self.metadata["description"],
            ),
            encoding="utf-8",
        )

    def _copy_icons(self) -> None:
        """Copies icon images to standard hicolor directories."""
        icon_512 = (
            self.build_dir
            / "usr"
            / "share"
            / "icons"
            / "hicolor"
            / "512x512"
            / "apps"
            / f"{self.app_id}.png"
        )
        icon_64 = (
            self.build_dir
            / "usr"
            / "share"
            / "icons"
            / "hicolor"
            / "64x64"
            / "apps"
            / f"{self.app_id}.png"
        )
        shutil.copy2(self.root_dir / "ico" / "x512.png", icon_512)
        shutil.copy2(self.root_dir / "ico" / "x64.png", icon_64)

    def _create_control_file(self) -> None:
        """Creates DEBIAN/control file for dpkg-deb."""
        control_path = self.build_dir / "DEBIAN" / "control"
        content = (
            f"Package: {self.pkg_name}\n"
            f"Version: {self.version}\n"
            "Section: utils\n"
            "Priority: optional\n"
            "Architecture: all\n"
            "Depends: python3 (>= 3.10), python3-gi, gir1.2-gtk-4.0, "
            "gir1.2-adw-1, libadwaita-1-0, python3-yaml, python3-requests\n"
            "Recommends: default-jre | openjdk-21-jre | openjdk-17-jre\n"
            f"Maintainer: {self.metadata['maintainer']}\n"
            f"Description: {self.metadata['description']}\n"
        )
        control_path.write_text(content, encoding="utf-8")

    def _create_maintainer_scripts(self) -> None:
        """Creates DEBIAN postinst and postrm maintainer scripts."""
        postinst_path = self.build_dir / "DEBIAN" / "postinst"
        postinst_content = (
            "#!/bin/sh\n"
            "set -e\n"
            'if [ "$1" = "configure" ]; then\n'
            f"    python3 -m compileall -q /usr/share/{self.pkg_name}\n"
            "fi\n"
        )
        postinst_path.write_text(postinst_content, encoding="utf-8")
        postinst_path.chmod(0o755)

        postrm_path = self.build_dir / "DEBIAN" / "postrm"
        applications_dir = self.metadata["applications_dir"]
        desktop_filename = f"{self.app_id}.desktop"
        desktop_marker = f"X-{self.app_id}-Managed=true"
        cleanup = (
            "    python3 - <<'PY'\n"
            "from pathlib import Path\n"
            "import pwd\n"
            f"marker = {desktop_marker!r}\n"
            f"app_name = {self.metadata['app_name']!r}\n"
            f"command = {self.metadata['command']!r}\n"
            "for user in pwd.getpwall():\n"
            f"    launcher = Path(user.pw_dir) / {applications_dir!r} / {desktop_filename!r}\n"
            "    try:\n"
            "        entry = launcher.read_text(encoding='utf-8')\n"
            "    except OSError:\n"
            "        continue\n"
            "    legacy = (\n"
            "        f'Name={app_name}\\n' in entry\n"
            "        and 'Categories=Game;\\n' in entry\n"
            "        and ('main.py' in entry or f'Exec={command}\\n' in entry)\n"
            "    )\n"
            "    if marker in entry or legacy:\n"
            "        try:\n"
            "            launcher.unlink()\n"
            "        except OSError:\n"
            "            pass\n"
            "PY\n"
        )
        postrm_content = (
            "#!/bin/sh\n"
            "set -e\n"
            'if [ "$1" = "remove" ] || [ "$1" = "purge" ]; then\n'
            f"{cleanup}"
            f"    rm -rf /usr/share/{self.pkg_name}\n"
            "fi\n"
        )
        postrm_path.write_text(postrm_content, encoding="utf-8")
        postrm_path.chmod(0o755)

    def build(self) -> Path:
        """Assembles directory structure and runs dpkg-deb."""
        self._prepare_dirs()
        self._copy_app_files()
        self._vendor_dependencies()
        self._create_wrapper()
        self._create_desktop_entry()
        self._copy_icons()
        self._create_control_file()
        self._create_maintainer_scripts()

        output_deb = self.dist_dir / f"{self.pkg_name}_{self.version}_all.deb"
        subprocess.run(
            ["dpkg-deb", "--build", str(self.build_dir), str(output_deb)],
            check=True,
        )
        shutil.rmtree(self.build_dir)
        return output_deb


if __name__ == "__main__":
    builder = DebPackageBuilder(Path(__file__).resolve().parents[2])
    output = builder.build()
    print(f"Built deb package: {output}")
