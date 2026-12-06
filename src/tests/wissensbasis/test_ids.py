"""Dokument-IDs sind Verweise aus Karten und Dossiers, also müssen sie eindeutig sein.

Gleicher Dateistamm und gleicher Inhalt in zwei Ordnern reichten bisher, um zweimal
dieselbe ID zu vergeben; `duplikat_von` zeigte dann auf die eigene ID zurück.
"""
from __future__ import annotations

from pathlib import Path

from wissensbasis.config import Fach
from wissensbasis.scan import scan

FACH = Fach("testfach")


def leeres_manifest() -> dict:
    return {"fach": "testfach", "quellenordner": "quellen-testfach", "dokumente": []}


def gleiche_dateien(project: Path, *pfade: str) -> None:
    quellen = project / "quellen-testfach"
    for pfad in pfade:
        ziel = quellen / pfad
        ziel.parent.mkdir(parents=True, exist_ok=True)
        ziel.write_text("Gleicher Inhalt in drei Ordnern.\n", encoding="utf-8")


def test_gleicher_stamm_und_inhalt_ergibt_trotzdem_eindeutige_ids(project):
    gleiche_dateien(project, "buecher/notiz.txt", "uebungen/notiz.txt", "uebungen/tief/notiz.txt")

    manifest, _changes = scan(FACH, leeres_manifest())

    ids = [doc["id"] for doc in manifest["dokumente"]]
    assert len(ids) == 3
    assert len(set(ids)) == 3, f"IDs doppelt vergeben: {ids}"


def test_duplikat_verweist_auf_ein_dokument_mit_demselben_inhalt(project):
    gleiche_dateien(project, "buecher/notiz.txt", "uebungen/notiz.txt", "uebungen/tief/notiz.txt")

    manifest, _changes = scan(FACH, leeres_manifest())

    by_id = {doc["id"]: doc for doc in manifest["dokumente"]}
    assert len(by_id) == len(manifest["dokumente"]), "IDs müssen einen eindeutigen Verweis erlauben"
    for doc in manifest["dokumente"]:
        ziel = doc.get("duplikat_von")
        if ziel is None:
            continue
        assert ziel != doc["id"], "duplikat_von zeigt auf die eigene ID"
        assert by_id[ziel]["sha256"] == doc["sha256"]


def test_scan_repariert_ids_die_im_alten_manifest_doppelt_vergeben_waren(project):
    gleiche_dateien(project, "buecher/notiz.txt", "uebungen/notiz.txt")
    alt, _changes = scan(FACH, leeres_manifest())
    for doc in alt["dokumente"]:  # so hinterliessen es Läufe vor der Korrektur
        doc["id"] = "notiz"

    manifest, changes = scan(FACH, alt)

    ids = [doc["id"] for doc in manifest["dokumente"]]
    assert len(set(ids)) == len(ids) == 2
    assert ids[0] == "notiz", "der erste Pfad behält seine ID, Verweise bleiben gültig"
    assert changes["umbenannt"] and "notiz ->" in changes["umbenannt"][0]
