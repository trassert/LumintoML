"""GitHub release helpers: version detection and grouped changelog."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import tomllib

SECTIONS = {
    "feat": "Features",
    "fix": "Fixes",
    "perf": "Performance",
    "refactor": "Refactoring",
    "docs": "Documentation",
    "build": "Build",
    "ci": "CI",
    "test": "Tests",
    "style": "Style",
    "chore": "Chores",
}
OTHER = "Other"


class Release:
    """Builds release metadata from git history and pyproject.toml."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def _git(self, *args: str) -> str:
        """Runs a git command and returns its stripped stdout."""
        return subprocess.run(
            ["git", *args],
            cwd=self.root,
            capture_output=True,
            check=True,
            text=True,
        ).stdout.strip()

    def version(self, ref: str = "HEAD") -> str:
        """Returns the project version at the given git ref."""
        data = self._git("show", f"{ref}:pyproject.toml")
        return tomllib.loads(data)["project"]["version"]

    def changed(self, before: str) -> str:
        """Returns the new version when it differs from the before ref."""
        try:
            old = self.version(before)
        except subprocess.CalledProcessError:
            return self.version()
        version = self.version()
        return version if version != old else ""

    def previous_tag(self) -> str:
        """Returns the latest tag reachable from HEAD, if any."""
        try:
            return self._git("describe", "--tags", "--abbrev=0")
        except subprocess.CalledProcessError:
            return ""

    def _commits(self, previous: str) -> list[tuple[str, str]]:
        """Returns hashes and subjects of commits after the previous tag."""
        rev = f"{previous}..HEAD" if previous else "HEAD"
        rows = self._git("log", "--no-merges", "--format=%H%x00%s", rev)
        commits = []
        for row in rows.splitlines():
            sha, subject = row.split("\x00", 1)
            commits.append((sha, subject))
        return commits

    def notes(self, repository: str, previous: str = "") -> str:
        """Returns grouped markdown notes for commits since the previous tag."""
        previous = previous or self.previous_tag()
        sections: dict[str, list[str]] = {}
        for sha, subject in self._commits(previous):
            kind, _, message = subject.partition(":")
            kind = kind.split("(", 1)[0].strip().lower()
            section = SECTIONS.get(kind, OTHER)
            text = message.strip() if kind in SECTIONS else subject
            link = f"[{sha[:7]}](https://github.com/{repository}/commit/{sha})"
            sections.setdefault(section, []).append(f"- {link} {text}")
        order = [*SECTIONS.values(), OTHER]
        blocks = [
            f"{name}:\n" + "\n".join(sections[name])
            for name in order
            if name in sections
        ]
        return "\n\n".join(blocks)


def main(argv: list[str]) -> int:
    """Runs a release helper command."""
    release = Release(Path(__file__).resolve().parents[1])
    if argv[:1] == ["changed"] and len(argv) == 2:
        version = release.changed(argv[1])
        if version:
            print(version)
        return 0
    if argv[:1] == ["notes"] and len(argv) >= 2:
        previous = argv[2] if len(argv) > 2 else ""
        print(release.notes(argv[1], previous))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
