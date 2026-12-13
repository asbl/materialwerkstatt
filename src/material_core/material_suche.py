"""Volltextsuche ueber den erschlossenen PDF-Bestand und die Quellen der Wissensbasis.

Zwei Bestaende landen im lokalen Index (``build/material-index.json``,
regenerierbar, nicht versioniert):

- die erschlossenen PDFs aus ``wissen/_pdf-erschliessung.json`` (Pfade relativ
  zu ``wissen/``), deren Text hier extrahiert wird;
- die Quellen der Fachdidaktik-Wissensbasis aus
  ``wissen/<fach>/_system/manifest.json`` (Pfade relativ zum Repo-Root, meist
  ``ressourcen/quellen/...``). Ihr Text kommt vollstaendig aus dem
  Zwischenspeicher, auch fuer Scans, deren PDF keine Textebene hat.

Scans ohne Textebene werden im Index als ``ohne_text`` vermerkt. Wurden sie
erkannt (``inv erschliessung-ocr``), fuellt der Index die leeren Seiten aus dem
Zwischenspeicher der Wissensbasis (``wissen/.cache/text/<pruefsumme>.jsonl``);
ohne Texterkennung bleiben sie stumm.
"""

from __future__ import annotations

import fcntl
import json
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from material_core.filesystem import atomic_write_text
from material_core.pdf_sources import MANIFEST_NAME, page_texts, read_manifest
from material_core.search_text import NORMALIZATION_VERSION, normalize_query, source_span

INDEX_NAME = "material-index.json"


def index_pfad(root: Path) -> Path:
    """Indexpfad zum Repo-Root (build/ ist ignoriert und regenerierbar)."""
    return root / "build" / INDEX_NAME


def _zwischenspeicher(wissen_root: Path, pruefsumme: str) -> list[dict]:
    """Erkannter Text einer Quelle, je Seite eine Zeile (Format der Wissensbasis)."""
    pfad = wissen_root / ".cache" / "text" / f"{pruefsumme}.jsonl"
    try:
        with pfad.open(encoding="utf-8") as datei:
            return [json.loads(zeile) for zeile in datei if zeile.strip()]
    except (OSError, ValueError):
        return []


def _seiten_mit_ocr(wissen_root: Path, pruefsumme: str, pfad: Path) -> list[str]:
    """Seitentexte aus der Textebene; leere Seiten kommen aus der Texterkennung.

    Eine vollstaendige Textebene bleibt unangetastet, damit der Index nicht
    hinter dem aktuellen Stand des PDFs zurueckfaellt.
    """
    seiten = page_texts(pfad)
    if seiten and all(text.strip() for text in seiten):
        return seiten
    erkannt = _zwischenspeicher(wissen_root, pruefsumme)
    if not erkannt:
        return seiten
    ergaenzt = list(seiten)
    for eintrag in erkannt:
        nummer = eintrag.get("p")
        text = " ".join(str(eintrag.get("t", "")).split())
        if isinstance(nummer, int) and 1 <= nummer <= len(ergaenzt) and not ergaenzt[nummer - 1].strip():
            ergaenzt[nummer - 1] = text
    return ergaenzt


def _quellen_der_wissensbasis(wissen_root: Path) -> dict[str, dict]:
    """Quellen aus den Fach-Manifesten mit ihrem Text aus dem Zwischenspeicher (Seiten bzw. Abschnitte)."""
    dokumente: dict[str, dict] = {}
    for manifest_pfad in sorted(wissen_root.glob("*/_system/manifest.json")):
        fach = manifest_pfad.parent.parent.name
        try:
            manifest = json.loads(manifest_pfad.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for doc in manifest.get("dokumente", []):
            if doc.get("duplikat_von") or not doc.get("sha256") or not doc.get("pfad"):
                continue
            eintraege = _zwischenspeicher(wissen_root, doc["sha256"])
            nummern = [eintrag.get("p") for eintrag in eintraege if isinstance(eintrag.get("p"), int)]
            if not nummern:
                continue
            seiten = [""] * max(nummern)
            for eintrag in eintraege:
                nummer = eintrag.get("p")
                if isinstance(nummer, int) and nummer >= 1:
                    seiten[nummer - 1] = " ".join(str(eintrag.get("t", "")).split())
            dokumente[doc["pfad"]] = {
                "seiten": seiten,
                "quelle": f"{fach}/{doc.get('id', '')}",
                "einheit": (doc.get("text") or {}).get("einheit") or "seite",
                "ohne_text": sum(1 for text in seiten if not text),
            }
    return dokumente


def baue_index(wissen_root: Path, ziel: Path | None = None) -> dict:
    """Texte aller erschlossenen PDFs und der Wissensbasis-Quellen sammeln und den Index schreiben."""
    eintraege = read_manifest(wissen_root / MANIFEST_NAME)["eintraege"]
    dokumente: dict[str, dict] = {}
    for _pruefsumme, eintrag in sorted(eintraege.items(), key=lambda paar: paar[1]["pfad"]):
        pfad = wissen_root / eintrag["pfad"]
        if not pfad.is_file():
            continue
        seiten = _seiten_mit_ocr(wissen_root, _pruefsumme, pfad)
        dokumente[eintrag["pfad"]] = {
            "seiten": seiten,
            "erschlossen": eintrag.get("erschlossen"),
            "ohne_text": sum(1 for text in seiten if not text),
        }
    for pfad, dokument in _quellen_der_wissensbasis(wissen_root).items():
        dokumente.setdefault(pfad, dokument)
    index = {
        "version": 2,
        "gebaut": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "dokumente": dokumente,
    }
    _normalisiere_index(index)
    ziel = ziel if ziel is not None else index_pfad(wissen_root.parent)
    with _index_sperre(ziel):
        _schreibe_index(ziel, index)
    return index


@contextmanager
def _index_sperre(pfad: Path):
    pfad.parent.mkdir(parents=True, exist_ok=True)
    with pfad.with_name(f"{pfad.name}.lock").open("a") as sperre:
        fcntl.flock(sperre, fcntl.LOCK_EX)
        yield


def _schreibe_index(pfad: Path, index: dict) -> None:
    atomic_write_text(pfad, json.dumps(index, ensure_ascii=False))


def _lese_index(pfad: Path) -> dict | None:
    try:
        index = json.loads(pfad.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return index if isinstance(index, dict) else None


def lade_index(root: Path, *, migrieren: bool = False) -> dict | None:
    """Liest den Index und speichert die Normalisierung auf Wunsch auch für spätere Prozesse."""
    pfad = index_pfad(root)
    index = _lese_index(pfad)
    if index is None or index.get("normalisierung") == NORMALIZATION_VERSION:
        return index
    if migrieren:
        try:
            with _index_sperre(pfad):
                # Ein gleichzeitiger Index-Neubau hat Vorrang vor den zuvor gelesenen Daten.
                aktuell = _lese_index(pfad)
                if aktuell is not None and aktuell.get("normalisierung") != NORMALIZATION_VERSION:
                    _normalisiere_index(aktuell)
                    _schreibe_index(pfad, aktuell)
                return aktuell
        except OSError:
            pass  # Auch in einem schreibgeschützten Arbeitsbereich bleibt die Suche nutzbar.
    _normalisiere_index(index)
    return index


def _normalisiere_index(index: dict) -> None:
    """Alte Indizes einmalig aus den vorhandenen Originaltexten ergänzen."""
    if index.get("normalisierung") == NORMALIZATION_VERSION:
        return
    for dokument in index.get("dokumente", {}).values():
        dokument["seiten_normalisiert"] = [normalize_query(text) for text in dokument.get("seiten", [])]
    index["normalisierung"] = NORMALIZATION_VERSION


@dataclass(frozen=True)
class Treffer:
    pfad: str
    seite: int
    ausschnitt: str
    einheit: str = "seite"


def suche(index: dict, begriff: str, limit: int = 20) -> list[Treffer]:
    """Teiltextsuche mit Umlaut-, Akzent- und Groß-/Kleinschreibungsnormalisierung."""
    needle = normalize_query(begriff).strip()
    if not needle:
        return []
    _normalisiere_index(index)
    treffer: list[Treffer] = []
    for pfad, dokument in sorted(index.get("dokumente", {}).items()):
        for nummer, normalisiert in enumerate(dokument["seiten_normalisiert"], start=1):
            position = normalisiert.find(needle)
            if position < 0:
                continue
            text = dokument["seiten"][nummer - 1]
            fundanfang, fundende = source_span(text, position, position + len(needle))
            start = max(0, fundanfang - 60)
            ende = fundende + 60
            ausschnitt = ("…" if start > 0 else "") + text[start:ende] + ("…" if ende < len(text) else "")
            treffer.append(Treffer(pfad, nummer, ausschnitt, dokument.get("einheit", "seite")))
            if len(treffer) >= limit:
                return treffer
    return treffer
