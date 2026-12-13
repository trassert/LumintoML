# LumintoML

<p align="center">
<a href=https://t.me/lumintoch><img src=https://img.shields.io/badge/Sponsored%20by-Luminto-purple?style=for-the-badge&logo=githubsponsors&logoColor=white></a>
<img src="https://img.shields.io/badge/Python-blue?style=for-the-badge&logo=python&logoColor=white" alt="Badge">
<img src="https://img.shields.io/badge/Ruff-FFC131?style=for-the-badge&logo=ruff&logoColor=white" alt="Badge">
<img src="https://img.shields.io/badge/Uv-FFC131?style=for-the-badge&logo=astral&logoColor=white" alt="Badge">
</p>

🐍 LumintoML (Luminto Minecraft Launcher) - Just a simple Minecraft launcher, written for Linux using Python and GTK4.

### Installation

APT repository for Debian and Ubuntu:

```sh
sudo mkdir -p /etc/apt/keyrings
sudo curl -fsSL https://trassert.github.io/LumintoML/lumintoml.gpg -o /etc/apt/keyrings/lumintoml.gpg
echo "deb [signed-by=/etc/apt/keyrings/lumintoml.gpg] https://trassert.github.io/LumintoML/ stable main" | sudo tee /etc/apt/sources.list.d/lumintoml.list
sudo apt update
sudo apt install lumintoml
```

Updates are installed with `sudo apt upgrade`.

### Supported features:
- [x] Profiles - allows you to easily manage multiple installations of Minecraft at once.
- [x] Popular mod loaders: Fabric, Forge, Neoforge, Vanilla
- [x] Download mods, modpacks, resourcepacks from Modrinth
- [x] Enable, disable, delete mods & resourcepacks
