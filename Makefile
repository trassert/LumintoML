dist: deb flatpak

deb:
	python3 packaging/deb/build.py

flatpak:
	python3 packaging/flatpak/build.py

clean:
	rm -rf dist

.PHONY: dist deb flatpak clean
