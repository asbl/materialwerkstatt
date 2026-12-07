"""Indexeinträge über Serverneustarts hinweg aufbewahren.

Nach einem Neustart muss sonst jede Quelle neu gelesen und geparst werden. Ein
gespeicherter Eintrag gilt nur, solange der Datei-Fingerprint (wie beim Cache im
Speicher) und der Programmstand unverändert sind. Der Cache ist entbehrlich:
Fehlt er oder ist er beschädigt, wird er neu aufgebaut.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
from pathlib import Path

from material_core.filesystem import atomic_write_text

LOG = logging.getLogger(__name__)


def _program_version() -> str:
    digest = hashlib.sha256()
    source_root = Path(__file__).resolve().parents[1]
    for package in ("material_core", "material_ui"):
        for source in sorted((source_root / package).glob("*.py")):
            digest.update(source.name.encode())
            digest.update(source.read_bytes())
    return digest.hexdigest()


class IndexStore:
    def __init__(self, config):
        self.root = config.root
        self.path = config.root / ".material-ui" / "index-cache.json"
        self.version = f"{_program_version()}:{int(config.remote_courses)}"
        self.lock = threading.Lock()

    def _linked(self) -> bool:
        return self.path.parent.is_symlink() or self.path.is_symlink()

    def _inside(self, value: str) -> Path:
        normal = os.path.normpath(value)
        if os.path.isabs(normal) or normal == ".." or normal.startswith(".." + os.sep):
            raise ValueError("Pfad ausserhalb des Projekts")
        return self.root / value

    def _relative(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    def load(self) -> tuple[dict, dict]:
        """(entry_cache, meta_cache) in der Form, die DocumentService verwendet."""
        try:
            if self._linked():
                return {}, {}
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if data["version"] != self.version:
                return {}, {}
            entries = {
                self._inside(key): (tuple(stamp), dict(entry), tuple(map(self._inside, pdfs)),
                                    tuple(map(self._inside, decks)))
                for key, (stamp, entry, pdfs, decks) in data["entries"].items()
            }
            meta = {self._inside(key): (tuple(stamp), dict(value)) for key, (stamp, value) in data["meta"].items()}
        except FileNotFoundError:
            return {}, {}
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
            LOG.warning("Gespeicherter Index wird neu aufgebaut: %s", error)
            return {}, {}
        return entries, meta

    def save(self, entries: dict, meta: dict) -> None:
        data = {"version": self.version, "entries": {}, "meta": {}}
        for path, (stamp, entry, pdfs, decks) in entries.items():
            try:
                data["entries"][self._relative(path)] = [
                    stamp, entry, [self._relative(item) for item in pdfs], [self._relative(item) for item in decks]]
            except ValueError:
                continue
        for path, (stamp, value) in meta.items():
            try:
                data["meta"][self._relative(path)] = [stamp, value]
            except ValueError:
                continue
        try:
            with self.lock:
                if self._linked():
                    return
                self.path.parent.mkdir(exist_ok=True)
                atomic_write_text(self.path, json.dumps(data, ensure_ascii=False, separators=(",", ":")))
        except (OSError, ValueError, TypeError) as error:
            LOG.warning("Index konnte nicht gespeichert werden: %s", error)
