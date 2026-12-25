"""Gemeinsames Editor-Bundle für Materialwerkstatt (offline) und Classroom (online).

`static/editor.bundle.js` entsteht mit `inv editor-bundle` aus `src/editor-app`. Die Materialwerkstatt
nutzt die Datei direkt aus diesem Ordner, Classroom installiert denselben Ordner als Paket
(`packages/material-editor`) aus einem festgelegten Commit.
"""

import hashlib
from functools import cache
from pathlib import Path


def bundle_path() -> Path:
    return Path(__file__).resolve().parent / "static" / "editor.bundle.js"


@cache
def _version(stamp: tuple[int, int]) -> str:
    return hashlib.sha256(bundle_path().read_bytes()).hexdigest()[:12]


def bundle_version() -> str:
    """Kennung des Inhalts: Nach jedem Neubau lädt der Browser die neue Datei."""
    stat = bundle_path().stat()
    return _version((stat.st_mtime_ns, stat.st_size))
