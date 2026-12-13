import json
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


class FlatpakPackageBuilder:
    """Builds and generates Flatpak manifests and build trees."""

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = root_dir.resolve()
        self.dist_dir = self.root_dir / "dist"
        self.flatpak_dist = self.dist_dir / "flatpak"
        self.packaging_dir = self.root_dir / "packaging" / "flatpak"
        self.metadata = read_metadata(self.root_dir)
        self.app_id = self.metadata["app_id"]
        self.pkg_name = self.metadata["app_name"].lower()

    def _generate_manifest(self) -> dict:
        """Generates Flatpak manifest dictionary."""
        return {
            "id": self.app_id,
            "runtime": "org.gnome.Platform",
            "runtime-version": "50",
            "sdk": "org.gnome.Sdk",
            "command": self.metadata["command"],
            "finish-args": [
                "--share=ipc",
                "--socket=fallback-x11",
                "--socket=wayland",
                "--device=dri",
                "--share=network",
                "--filesystem=xdg-run/dconf",
                "--filesystem=host",
                "--talk-name=org.freedesktop.Flatpak",
                "--talk-name=org.freedesktop.portal.*",
            ],
            "modules": [
                {
                    "name": self.pkg_name,
                    "buildsystem": "simple",
                    "build-commands": [
                        f"mkdir -p /app/share/{self.pkg_name} /app/bin /app/share/applications /app/share/icons/hicolor/512x512/apps /app/share/icons/hicolor/64x64/apps",
                        f"cp main.py /app/share/{self.pkg_name}/",
                        f"cp -r modules defaults i18n ico /app/share/{self.pkg_name}/",
                        f"cp packaging/flatpak/config.yml /app/share/{self.pkg_name}/config.yml",
                        f'printf "#!/bin/sh\\ncd /app/share/{self.pkg_name}\\nexec python3 main.py \\"\\$@\\"\\n" > /app/bin/{self.pkg_name}',
                        f"chmod +x /app/bin/{self.pkg_name}",
                        f"ln -sf /app/bin/{self.pkg_name} /app/bin/{self.metadata['command']}",
                        f"cp packaging/flatpak/{self.app_id}.desktop /app/share/applications/",
                        f"cp ico/x512.png /app/share/icons/hicolor/512x512/apps/{self.app_id}.png",
                        f"cp ico/x64.png /app/share/icons/hicolor/64x64/apps/{self.app_id}.png",
                    ],
                    "sources": [
                        {
                            "type": "dir",
                            "path": "../..",
                        }
                    ],
                }
            ],
        }

    def _write_desktop_file(self) -> None:
        """Writes desktop shortcut file in packaging/flatpak directory."""
        self.packaging_dir.mkdir(parents=True, exist_ok=True)
        desktop_file = self.packaging_dir / f"{self.app_id}.desktop"
        desktop_file.write_text(
            desktop_entry(
                name=self.metadata["app_name"],
                exec_path=self.metadata["command"],
                icon=self.app_id,
                comment=self.metadata["description"],
            ),
            encoding="utf-8",
        )

    def _write_config(self) -> None:
        """Writes the installed config with the packaged version filled in."""
        self.packaging_dir.mkdir(parents=True, exist_ok=True)
        (self.packaging_dir / "config.yml").write_text(
            installed_config(
                self.root_dir / "defaults" / "config.yml",
                self.metadata["version"],
            ),
            encoding="utf-8",
        )

    def _generate_flatpakref(self) -> None:
        """Generates .flatpakref launcher file for remote distribution."""
        ref_file_packaging = self.packaging_dir / f"{self.app_id}.flatpakref"
        ref_file_dist = self.flatpak_dist / f"{self.app_id}.flatpakref"

        content = (
            "[Flatpak Ref]\n"
            f"Title={self.metadata['app_name']}\n"
            f"Name={self.app_id}\n"
            "Branch=main\n"
            "IsRuntime=false\n"
            "RuntimeRepo=https://dl.flathub.org/repo/flathub.flatpakrepo\n"
        )
        ref_file_packaging.write_text(content, encoding="utf-8")
        ref_file_dist.write_text(content, encoding="utf-8")

    def _generate_local_install_script(self) -> None:
        """Generates helper script to install from local repo."""
        script_file = self.flatpak_dist / "install-local.sh"
        content = (
            "#!/bin/bash\n"
            "set -euo pipefail\n"
            'REPO_DIR="$(dirname "$0")/repo"\n'
            f'APP_ID="{self.app_id}"\n'
            'flatpak --user remote-add --if-not-exists --no-gpg-verify local-repo "$REPO_DIR"\n'
            'flatpak --user install -y local-repo "$APP_ID"\n'
        )
        script_file.write_text(content, encoding="utf-8")
        script_file.chmod(0o755)

    def build(self) -> Path:
        """Creates manifest files and runs flatpak-builder if available."""
        self.flatpak_dist.mkdir(parents=True, exist_ok=True)
        self.packaging_dir.mkdir(parents=True, exist_ok=True)

        self._write_desktop_file()
        self._write_config()
        self._generate_flatpakref()
        self._generate_local_install_script()
        manifest_data = self._generate_manifest()

        manifest_file_packaging = self.packaging_dir / f"{self.app_id}.json"
        manifest_file_dist = self.flatpak_dist / f"{self.app_id}.json"

        manifest_str = json.dumps(manifest_data, indent=4)
        manifest_file_packaging.write_text(manifest_str, encoding="utf-8")
        manifest_file_dist.write_text(manifest_str, encoding="utf-8")

        builder_bin = shutil.which("flatpak-builder")
        flatpak_bin = shutil.which("flatpak")
        if builder_bin:
            build_dir = self.flatpak_dist / "build"
            repo_dir = self.flatpak_dist / "repo"
            bundle_file = (
                self.dist_dir
                / f"{self.pkg_name}_{self.metadata['version']}.flatpak"
            )
            cmd = [
                builder_bin,
                "--force-clean",
                "--repo=" + str(repo_dir),
                str(build_dir),
                str(manifest_file_dist),
            ]
            subprocess.run(cmd, check=True)

            if flatpak_bin:
                subprocess.run(
                    [
                        flatpak_bin,
                        "build-bundle",
                        str(repo_dir),
                        str(bundle_file),
                        self.app_id,
                    ],
                    check=True,
                )

        return manifest_file_dist


if __name__ == "__main__":
    builder = FlatpakPackageBuilder(Path(__file__).resolve().parents[2])
    output = builder.build()
    print(f"Generated Flatpak manifest: {output}")
