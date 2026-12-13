"""Digitale Übungen: stellt den Lernapps-Katalog als Interface @uebungen bereit.

Keine eigene Ansicht — die Übungen stehen im Frontmatter der Arbeitsblätter und erscheinen in der
Vorschau der Ansicht „Online“. Das Plugin `online` fragt dieses Interface beim Veröffentlichen.
Die Sammlungen für Mathe und Informatik werden in den Nachbarordnern oder über die
jeweilige Umgebungsvariable gefunden.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path

from material_ui.plugins.uebungen import katalog as k


class Uebungsauswahl:
    def __init__(self, katalog):
        self.katalog = katalog

    def aus_frontmatter(self, metadata, quelle, prefix=""):
        if (metadata or {}).get("uebungen") in (None, "", []):
            return [], []
        return k.aus_frontmatter(metadata, self.katalog(), quelle, prefix)

    def aus_einheit(self, folder, pflicht=()):
        if not (folder / k.SET_FILE).is_file():
            return [], []
        return k.aus_einheit(folder, self.katalog(), pflicht)


class Uebungen(Uebungsauswahl):
    def __init__(self, *sammlungen: Path | None):
        self.sammlungen = tuple(base for base in sammlungen if base is not None)
        super().__init__(self._lade_katalog)

    def durchlauf(self):
        return Uebungsauswahl(cache(self.katalog))

    def _lade_katalog(self) -> dict:
        katalog = {}
        dateien = set()
        for base in self.sammlungen:
            for name, app in k.load_katalog(base).items():
                # Der Klassenordner hat nur einen Dateinamen pro App.
                if name not in katalog and app["datei"] not in dateien:
                    katalog[name] = app
                    dateien.add(app["datei"])
        return katalog

    @staticmethod
    def url(s, klasse, datum):
        return k.url(s, klasse, datum)

    def datei(self, s) -> Path | None:
        """Gebaute App-Datei (dist/<datei>) oder None."""
        if s.get("dateipfad"):
            path = Path(s["dateipfad"])
            return path if path.is_file() else None
        return next((path for base in self.sammlungen if (path := base / "dist" / s["datei"]).is_file()), None)


def register(ctx) -> None:
    ctx.register_service("uebungen", Uebungen(*k.lernapps_dirs()))
