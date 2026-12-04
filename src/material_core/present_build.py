"""Vite-Build der Präsentationsansicht für Installationen aus dem Quellcode."""

from __future__ import annotations

import fcntl
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

APP_PATH = Path("src/excalideck/present")


class PresentBuildError(RuntimeError):
    pass


def build_present(app_dir: Path, *, rebuild: bool = False) -> Path:
    """Liefert dist und ersetzt einen vorhandenen Build erst nach erfolgreichem npm-Build."""
    app_dir = app_dir.resolve()
    dist = app_dir / "dist"
    if not rebuild and (dist / "index.html").is_file():
        return dist

    try:
        # npm ci ersetzt node_modules. Serialisiere parallele Builds im selben Klon.
        lock = os.open(app_dir, os.O_RDONLY)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if rebuild or not (dist / "index.html").is_file():
                _compile(app_dir, dist)
        finally:
            os.close(lock)
    except FileNotFoundError as error:
        if error.filename == "npm":
            raise PresentBuildError("Für die Präsentationsansicht bitte Node.js und npm installieren.") from error
        raise PresentBuildError(f"Präsentations-Build fehlgeschlagen: {error}") from error
    except (OSError, subprocess.SubprocessError) as error:
        raise PresentBuildError(f"Präsentations-Build fehlgeschlagen: {error}") from error
    return dist


def _compile(app_dir: Path, dist: Path) -> None:
    subprocess.run(["npm", "ci", "--include=dev", "--no-audit", "--no-fund"],
                   cwd=app_dir, check=True, timeout=300)
    with TemporaryDirectory(dir=app_dir / "node_modules") as temp_dir:
        build = Path(temp_dir) / "dist"
        subprocess.run(["npm", "run", "build", "--", "--outDir", str(build)],
                       cwd=app_dir, check=True, timeout=300)
        if not (build / "index.html").is_file():
            raise PresentBuildError("Präsentations-Build hat keine index.html erzeugt.")

        previous = Path(temp_dir) / "previous"
        if dist.exists():
            dist.rename(previous)
        try:
            build.rename(dist)
        except OSError:
            if previous.exists():
                previous.rename(dist)
            raise
