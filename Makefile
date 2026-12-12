PKGDIR := $(shell pwd)
VERSION := $(shell python3 -c "import tomllib;print(tomllib.load(open('pyproject.toml', 'rb'))['project']['version'])")
APPID := $(shell python3 -c "import yaml;print(yaml.safe_load(open('defaults/config.yml'))['app']['id'])")

dist: deb flatpak

deb:
	python3 packaging/deb/build.py

flatpak:
	python3 packaging/flatpak/build.py

clean:
	rm -rf dist

.PHONY: dist deb flatpak clean
