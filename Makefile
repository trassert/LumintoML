dist: deb flatpak windows

deb:
	python3 packaging/deb/build.py

flatpak:
	python3 packaging/flatpak/build.py

windows:
	python3 packaging/windows/build.py

clean:
	rm -rf dist

.PHONY: dist deb flatpak windows clean
