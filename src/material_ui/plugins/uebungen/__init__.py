"""Digitale Übungen: stellt den Lernapps-Katalog als Interface @uebungen bereit.

Keine eigene Ansicht — die Übungen stehen im Frontmatter der Arbeitsblätter und erscheinen in der
Vorschau der Ansicht „Online“. Das Plugin `online` fragt dieses Interface beim Veröffentlichen.
Ordner der Lernapps: Umgebungsvariable MATERIAL_LERNAPPS_DIR, sonst ../mathe-apps-container (bzw. ../mathe-apps, ../mathe-lernapps) neben dem Werkzeugrepo.
"""

from __future__ import annotations

from pathlib import Path

from material_ui.plugins.uebungen import katalog as k


class Uebungen:
    def __init__(self, base: Path | None):
        self.base = base

    def katalog(self) -> dict:
        return k.load_katalog(self.base)

    def aus_frontmatter(self, metadata, quelle, prefix=""):
        return k.aus_frontmatter(metadata, self.katalog(), quelle, prefix)

    def aus_einheit(self, folder, pflicht=()):
        return k.aus_einheit(folder, self.katalog(), pflicht)

    @staticmethod
    def url(s, klasse, datum):
        return k.url(s, klasse, datum)

    def datei(self, s) -> Path | None:
        """Gebaute App-Datei (dist/<datei>) oder None."""
        if self.base is None:
            return None
        path = self.base / "dist" / s["datei"]
        return path if path.is_file() else None


def register(ctx) -> None:
    ctx.register_service("uebungen", Uebungen(k.lernapps_dir()))
