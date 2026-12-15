"""CHANGELOG.md for releases: one version's section becomes its GitHub Release notes, and the first points of a
release's notes are what the app's "new version" notice shows (updates.py).

`python -m app.changelog v1.2.3` prints that version's notes for the release workflow. It fails when the tag isn't
the app's `__version__` or the changelog has no section for it, so a release can't go out with the wrong number or
empty notes. It imports nothing from the app but the version, so it needs no data folder.
"""
import re
import sys
from pathlib import Path

from . import __version__

PATH = Path(__file__).resolve().parent.parent / "CHANGELOG.md"
_HEAD = re.compile(r"##\s+\[?v?(\d+\.\d+\.\d+)\]?(?:\s.*)?")  # "## v1.2.3 — 2026-12-15", "## [1.2.3]"
_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")


def section(text: str, version: str) -> str | None:
    """The notes under `## v<version>`, up to the next `## ` heading; None when there's no such section or it's empty."""
    version = version.removeprefix("v")
    out = None
    for line in text.splitlines():
        if line.startswith("## "):
            if out is not None:
                break
            m = _HEAD.fullmatch(line.rstrip())
            if m and m.group(1) == version:
                out = []
        elif out is not None:
            out.append(line)
    notes = "\n".join(out or []).strip()
    return notes or None


def points(notes: str, limit: int = 4, width: int = 160) -> list[str]:
    """The first top-level bullet points of release notes, as plain text (no links, bold or code marks), each cut to
    `width` characters: what fits in a short notice."""
    out = []
    for line in (notes or "").splitlines():
        if not re.match(r"[-*+] \S", line):  # top-level bullets only; nested ones are details
            continue
        text = _LINK.sub(r"\1", line[2:])
        text = re.sub(r"(\*\*|__|`)", "", text).strip()
        if len(text) > width:  # end on a whole sentence when one fits well, else on a word
            cut = text[:width]
            dot = cut.rfind(". ")
            text = cut[:dot + 1] if dot >= width // 2 else cut.rsplit(" ", 1)[0].rstrip(" ,;:—-") + "…"
        out.append(text)
        if len(out) == limit:
            break
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: python -m app.changelog vX.Y.Z", file=sys.stderr)
        return 2
    tag = argv[0].strip()
    if not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
        print(f"::error::The tag {tag!r} isn't a version tag like v1.2.3", file=sys.stderr)
        return 1
    if tag[1:] != __version__:
        print(f"::error::The tag {tag} doesn't match the app version {__version__} (app/__init__.py)", file=sys.stderr)
        return 1
    notes = section(PATH.read_text(encoding="utf-8"), __version__)
    if not notes:
        print(f"::error::CHANGELOG.md has no notes under '## v{__version__}'", file=sys.stderr)
        return 1
    print(notes)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
