from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from material_core import workspace
from material_ui.errors import InvalidInput


def _within(path: Path, base: Path) -> bool:
    """Wie ``path.is_relative_to(base)``, aber ohne ein Path-Objekt je Elternordner.

    Läuft beim Indexaufbau mehrfach pro Datei.
    """
    value, prefix = str(path), str(base)
    return value == prefix or value.startswith(prefix.rstrip(os.sep) + os.sep)


@dataclass(frozen=True)
class AppConfig:
    root: Path
    quarto: str = "quarto"
    preview_port: int = 8767
    qmd_cache_ttl: float = 15.0
    course_cache_ttl: float = 5.0
    claude_bin: str = "claude"
    codex_bin: str = "codex"
    vibe_bin: str = "vibe"
    mistral_admin_api_key: str = ""
    codex_model: str = "gpt-6.1-sol"
    # Auswahlliste der Modelle im Chat (Aliase bzw. Modellnamen der CLI); leer = keine Wahl.
    claude_models: tuple[str, ...] = ("sonnet", "opus", "haiku")
    codex_models: tuple[str, ...] = ()
    # Denkaufwand (--effort) der Claude-CLI: low, medium, high, xhigh oder max.
    claude_effort: str = "medium"
    # Codex/Vibe haben nicht abschaltbare Datei-Werkzeuge und laufen nur in einer
    # bwrap-Sandbox; True erlaubt sie bewusst auch ohne bwrap (unsicher).
    chat_allow_unsandboxed: bool = False
    remote_courses: bool = field(init=False, default=False)

    def __post_init__(self):
        object.__setattr__(self, "root", self.root.resolve())
        object.__setattr__(self, "remote_courses", bool(workspace.course_server(self.root)[0]))

    def is_local_course_path(self, path: Path, resolved: Path | None = None) -> bool:
        """`resolved` (= ``path.resolve()``) spart Aufrufern mit bereits aufgeloestem Pfad
        den erneuten resolve(); der kostet je Pfadkomponente einen lstat."""
        if not self.remote_courses:
            return False
        directory = self.root / "unterricht" / "kurse"
        if _within(path, directory):
            return True
        if resolved is None:
            resolved = path.resolve()
        return _within(resolved, directory) or _within(resolved, directory.resolve())

    def safe_path(self, value: str) -> Path:
        if not value:
            raise InvalidInput("Pfad fehlt.")
        path = self.root / value
        candidate = path.resolve()
        if not _within(candidate, self.root):
            raise InvalidInput("Pfad liegt ausserhalb des Projekts.")
        if _within(candidate, self.root / "foerderempfehlungen"):
            raise InvalidInput("Personenbezogener Bereich ist im Materialeditor gesperrt.")
        if self.is_local_course_path(path, candidate):
            raise InvalidInput("Kursquellen werden auf dem Kursserver bearbeitet. Öffne den Kurs unter Kurse.")
        return candidate

    def safe_visible_path(self, value: str) -> Path:
        path = self.safe_path(value)
        # safe_path hat bereits aufgeloest und Projekt, Foerderbereich und Kursquellen
        # geprueft; uebrig bleibt nur der Test auf versteckte Pfadteile.
        if not self._visible_resolved(path):
            raise InvalidInput("Versteckte Pfade sind nicht erlaubt.")
        return path

    def is_visible(self, path: Path) -> bool:
        resolved = path.resolve()
        if self.is_local_course_path(path, resolved):
            return False
        return (_within(resolved, self.root)
                and not _within(resolved, self.root / "foerderempfehlungen")
                and self._visible_resolved(resolved))

    def _visible_resolved(self, resolved: Path) -> bool:
        return not any(part.startswith(".") for part in resolved.relative_to(self.root).parts)

    def relative(self, path: Path | None) -> str | None:
        return path.resolve().relative_to(self.root).as_posix() if path else None
