import json
import shutil
import subprocess
from pathlib import Path

import tomllib
import yaml


class FlatpakPackageBuilder:
    """Builds and generates Flatpak manifests and build trees."""

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = root_dir.resolve()
        self.dist_dir = self.root_dir / "dist"
        self.flatpak_dist = self.dist_dir / "flatpak"
        self.packaging_dir = self.root_dir / "packaging" / "flatpak"
        self.metadata = self._read_metadata()
        self.app_id = self.metadata["app_id"]
        self.pkg_name = self.metadata["app_name"].lower()

    def _read_metadata(self) -> dict[str, str]:
        """Reads metadata from pyproject.toml and defaults/config.yml."""
        pyproject_path = self.root_dir / "pyproject.toml"
        config_path = self.root_dir / "defaults" / "config.yml"

        with pyproject_path.open("rb") as f:
            pyproject_data = tomllib.load(f)

        with config_path.open("r", encoding="utf-8") as f:
            config_data = yaml.safe_load(f)

        project = pyproject_data.get("project", {})
        app_cfg = config_data.get("app", {})

        return {
            "app_id": app_cfg.get("id", "bit.trassert.LumintoML"),
            "app_name": app_cfg.get("name", "LumintoML"),
            "version": project.get("version", "0.1.0"),
            "description": project.get(
                "description", "Minecraft GTK4 launcher"
            ),
        }

    def _generate_manifest(self) -> dict:
        """Generates Flatpak manifest dictionary."""
        repo_rel_path = "../.."
        return {
            "id": self.app_id,
            "runtime": "org.gnome.Platform",
            "runtime-version": "50",
            "sdk": "org.gnome.Sdk",
            "command": self.pkg_name,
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
                        "python3 -m pip install --no-deps --prefix=/app sycm minecraft-launcher-lib requests urllib3 idna certifi charset-normalizer PyYAML",
                        f"mkdir -p /app/share/{self.pkg_name} /app/bin /app/share/applications /app/share/icons/hicolor/512x512/apps /app/share/icons/hicolor/64x64/apps",
                        f"cp main.py /app/share/{self.pkg_name}/",
                        f"cp -r modules defaults i18n ico /app/share/{self.pkg_name}/",
                        f"cp defaults/config.yml /app/share/{self.pkg_name}/config.yml",
                        f'printf "#!/bin/sh\\ncd /app/share/{self.pkg_name}\\nexec python3 main.py \\"\\$@\\"\\n" > /app/bin/{self.pkg_name}',
                        f"chmod +x /app/bin/{self.pkg_name}",
                        f"ln -sf /app/bin/{self.pkg_name} /app/bin/luminto",
                        f"cp packaging/flatpak/{self.app_id}.desktop /app/share/applications/",
                        f"cp ico/x512.png /app/share/icons/hicolor/512x512/apps/{self.app_id}.png",
                        f"cp ico/x64.png /app/share/icons/hicolor/64x64/apps/{self.app_id}.png",
                    ],
                    "sources": [
                        {
                            "type": "dir",
                            "path": repo_rel_path,
                        }
                    ],
                }
            ],
        }

    def _write_desktop_file(self) -> None:
        """Writes desktop shortcut file in packaging/flatpak directory."""
        self.packaging_dir.mkdir(parents=True, exist_ok=True)
        desktop_file = self.packaging_dir / f"{self.app_id}.desktop"
        content = (
            "[Desktop Entry]\n"
            f"Name={self.metadata['app_name']}\n"
            f"Exec={self.pkg_name}\n"
            f"Icon={self.app_id}\n"
            "Type=Application\n"
            "Categories=Game;\n"
            f"Comment={self.metadata['description']}\n"
            "Terminal=false\n"
        )
        desktop_file.write_text(content, encoding="utf-8")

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
            f'REPO_DIR="$(dirname "$0")/repo"\n'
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
