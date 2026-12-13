"""Unsichtbare Textebene für gescannte PDFs.

Die Texterkennung (`extract.ocr_document`) schreibt ihren Text nur in den Zwischenspeicher
`wissen/.cache/text/`. Damit sind Scans in jedem PDF-Betrachter weder durchsuchbar noch kopierbar.
Dieses Modul legt über jede Seite ohne eigene Textebene eine unsichtbare, positionierte Textschicht
(Tesseract `textonly_pdf`, wie bei ocrmypdf), prüft das Ergebnis und ersetzt dann das Original.

Reihenfolge: erst OCR, dann Komprimierung, dann Textebene. Ghostscript würde eine vorher eingebettete
Schicht neu schreiben, und die Gütetests der Komprimierung vergleichen gegen den OCR-Zwischenspeicher.
Der Zwischenspeicher bleibt unverändert die Textquelle der Wissensbasis; nur die Prüfsumme wandert mit.
"""
from __future__ import annotations

import collections
import os
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pymupdf

from .config import ROOT, Fach
from .extract import EMPTY_PAGE_CHARS, OCR_DEFAULT_LANGUAGE, OCR_LANGUAGES, OCR_TIMEOUT, cache_path, load_pages, ocr_language
from .komprimieren import FINAL_STATUS as KOMPRIMIERUNG_FERTIG
from .komprimieren import _gray, _rewrite_note_hashes, spread, visual_similarity, word_overlap
from .scan import file_hash, save_manifest

TEMP_PREFIX = ".textebene-"
DPI = 200
FINAL_STATUS = {"eingebettet", "nicht_noetig", "qualitaet_nicht_bestanden", "fehler", "verschluesselt"}

# Die Schicht ist unsichtbar: das Seitenbild darf sich praktisch nicht ändern.
MAX_SICHT_ABWEICHUNG = 1.0
MIN_SICHT_KORRELATION = 0.999
# Eingebetteter Text gegen den Zwischenspeicher (gleiche Engine, gleiche Auflösung).
MIN_TEXT_MITTEL = 0.85
MIN_TEXT_EINZELN = 0.60
MIN_ZEICHEN_VERGLEICH = 400
# Schutz gegen ausufernde Dateien (z. B. wenn Schriften nicht zusammengelegt werden).
MAX_WACHSTUM = 0.5
WACHSTUM_SOCKEL = 512 * 1024


class SeitenFehler(Exception):
    """Eine Seite ließ sich nicht rendern oder erkennen; sie bleibt ohne Textebene."""


def _temporary(source: Path) -> Path:
    # Endung .pdf wegen AppArmor (qpdf), führender Punkt, damit der Scan sie übergeht.
    return source.with_name(f"{TEMP_PREFIX}{source.stem}.tmp.pdf")


def _textseite(pdf: Path, nummer: int, sprache: str, ordner: Path) -> Path:
    """Reine Text-PDF einer Seite in Anzeige-Ausrichtung (so wie pdftoppm sie rendert)."""
    bild = ordner / f"s{nummer}"
    ziel = ordner / f"t{nummer}"
    try:
        subprocess.run(
            ["pdftoppm", "-r", str(DPI), "-gray", "-png", "-singlefile", "-f", str(nummer), "-l", str(nummer),
             str(pdf), str(bild)],
            check=True, capture_output=True, timeout=OCR_TIMEOUT,
        )
        subprocess.run(
            ["tesseract", str(bild.with_suffix(".png")), str(ziel), "-l", sprache, "--psm", "3", "--dpi", str(DPI),
             "-c", "textonly_pdf=1", "pdf"],
            check=True, capture_output=True, timeout=OCR_TIMEOUT, env={**os.environ, "OMP_THREAD_LIMIT": "1"},
        )
    except (subprocess.SubprocessError, OSError) as error:
        raise SeitenFehler(f"Seite {nummer}: {type(error).__name__}") from error
    finally:
        bild.with_suffix(".png").unlink(missing_ok=True)
    return ziel.with_suffix(".pdf")


def ueberlagern(seite: pymupdf.Page, textdokument: pymupdf.Document) -> None:
    """Text-PDF (Anzeige-Ausrichtung) deckungsgleich über eine Seite legen, auch bei /Rotate."""
    drehung = seite.rotation
    if drehung:
        seite.set_rotation(0)
    seite.show_pdf_page(seite.rect, textdokument, 0, overlay=True, rotate=drehung)
    if drehung:
        seite.set_rotation(drehung)


def seiten_ohne_text(pdf: pymupdf.Document, cached: list[dict]) -> list[int]:
    """1-basierte Seiten, die erkannten Text im Zwischenspeicher, aber keine eigene Textebene haben."""
    erkannt = {page["p"] for page in cached if page.get("ocr") and len(page["t"].strip()) >= EMPTY_PAGE_CHARS}
    return [
        nummer for nummer in sorted(erkannt)
        if 1 <= nummer <= pdf.page_count and len(pdf[nummer - 1].get_text().strip()) < EMPTY_PAGE_CHARS
    ]


def _pruefen(quelle: Path, kandidat: Path, seiten: list[int], cached: list[dict]) -> tuple[list[str], dict]:
    fehler: list[str] = []
    kennzahlen: dict = {}
    with pymupdf.open(quelle) as alt, pymupdf.open(kandidat) as neu:
        if alt.page_count != neu.page_count:
            return [f"Seitenzahl {alt.page_count} -> {neu.page_count}"], kennzahlen
        schlechteste_abweichung, schlechteste_korrelation = 0.0, 1.0
        for index in spread(alt.page_count, 5):
            abweichung, korrelation = visual_similarity(_gray(alt, index), _gray(neu, index))
            schlechteste_abweichung = max(schlechteste_abweichung, abweichung)
            schlechteste_korrelation = min(schlechteste_korrelation, korrelation)
        kennzahlen.update(sicht_abweichung=round(schlechteste_abweichung, 2),
                          sicht_korrelation=round(schlechteste_korrelation, 4))
        if schlechteste_abweichung > MAX_SICHT_ABWEICHUNG or schlechteste_korrelation < MIN_SICHT_KORRELATION:
            fehler.append(f"Seitenbild verändert (Abweichung {schlechteste_abweichung:.2f}, "
                          f"Korrelation {schlechteste_korrelation:.4f})")
        texte = {page["p"]: page["t"] for page in cached}
        auswahl = [seiten[index] for index in spread(len(seiten), 8)] if seiten else []
        werte = [
            word_overlap(texte[nummer], neu[nummer - 1].get_text())
            for nummer in auswahl if len(texte.get(nummer, "").strip()) >= MIN_ZEICHEN_VERGLEICH
        ]
        if werte:
            mittel = sum(werte) / len(werte)
            kennzahlen.update(text_min=round(min(werte), 3), text_mittel=round(mittel, 3))
            if min(werte) < MIN_TEXT_EINZELN or mittel < MIN_TEXT_MITTEL:
                fehler.append(f"Eingebetteter Text weicht vom Zwischenspeicher ab "
                              f"(min {min(werte):.2f}, Mittel {mittel:.2f})")
    vorher, nachher = quelle.stat().st_size, kandidat.stat().st_size
    if nachher > vorher * (1 + MAX_WACHSTUM) + WACHSTUM_SOCKEL:
        fehler.append(f"Datei wächst zu stark ({vorher / 1e6:.1f} -> {nachher / 1e6:.1f} MB)")
    return fehler, kennzahlen


def _finalize(fach: Fach, manifest: dict, doc: dict, alt: str, neu: str) -> None:
    """Karten, Zwischenspeicher und Manifest auf die neue Prüfsumme umstellen (die Datei liegt schon an ihrem Platz)."""
    _rewrite_note_hashes(fach, doc["id"], alt, neu)
    if not cache_path(neu).exists() and cache_path(alt).exists():
        shutil.copy2(cache_path(alt), cache_path(neu))
    if not any(other is not doc and other["sha256"] == alt for other in manifest["dokumente"]):
        cache_path(alt).unlink(missing_ok=True)
    stat = (ROOT / doc["pfad"]).stat()
    doc.update(sha256=neu, groesse=stat.st_size, mtime_ns=stat.st_mtime_ns)
    info = doc["textebene"]
    info.update(status="eingebettet", nachher_bytes=stat.st_size)
    info.pop("neu_sha256", None)
    save_manifest(fach, manifest)


def recover(fach: Fach, manifest: dict, log=print) -> None:
    """Einen zwischen Dateitausch und Manifest unterbrochenen Lauf abschließen oder zurücknehmen."""
    if fach.quellen.exists():
        for rest in fach.quellen.rglob(f"{TEMP_PREFIX}*"):
            rest.unlink(missing_ok=True)
    for doc in manifest["dokumente"]:
        info = doc.get("textebene") or {}
        if info.get("status") != "ausstehend" or not (ROOT / doc["pfad"]).exists():
            continue
        aktuell = file_hash(ROOT / doc["pfad"])
        if aktuell == info["neu_sha256"]:
            log(f"[{fach.name}] Textebene von {doc['pfad']} wird abgeschlossen")
            _finalize(fach, manifest, doc, doc["sha256"], aktuell)
        elif aktuell == doc["sha256"]:
            if not any(other["sha256"] == info["neu_sha256"] for other in manifest["dokumente"]):
                cache_path(info["neu_sha256"]).unlink(missing_ok=True)
            doc.pop("textebene")
            save_manifest(fach, manifest)
        else:
            info["status"] = "unklar"
            save_manifest(fach, manifest)
            log(f"[{fach.name}] WARNUNG: {doc['pfad']} passt weder zum alten noch zum neuen Hash")


def skip_reason(doc: dict) -> str | None:
    """Gründe, ein Dokument (noch) nicht anzufassen; None heißt: bearbeiten."""
    if (doc.get("text") or {}).get("status") == "needs_ocr":
        return "erst_ocr"
    if (doc.get("komprimierung") or {}).get("status") not in KOMPRIMIERUNG_FERTIG:
        return "erst_komprimieren"
    if not (doc.get("text") or {}).get("ocr_seiten"):
        return "nicht_noetig"
    return None


def embed_document(fach: Fach, manifest: dict, doc: dict, workers: int = 6, dry_run: bool = False,
                   log=print) -> tuple[str, dict]:
    grund = skip_reason(doc)
    if grund:
        if grund == "nicht_noetig" and not dry_run:
            doc["textebene"] = {"status": grund}
        return grund, {}
    quelle = ROOT / doc["pfad"]
    cached = load_pages(doc["sha256"])
    sprache = ocr_language(doc)
    if sprache not in OCR_LANGUAGES:
        sprache = OCR_DEFAULT_LANGUAGE
    kandidat = _temporary(quelle)
    start = time.monotonic()
    try:
        with pymupdf.open(quelle) as pdf:
            if pdf.needs_pass or pdf.is_encrypted:
                if not dry_run:
                    doc["textebene"] = {"status": "verschluesselt"}
                return "verschluesselt", {}
            seiten = seiten_ohne_text(pdf, cached)
            if not seiten:
                if not dry_run:
                    doc["textebene"] = {"status": "nicht_noetig"}
                return "nicht_noetig", {}
            fehlseiten: list[int] = []
            with tempfile.TemporaryDirectory(prefix="textebene-") as ordner:
                def arbeit(nummer: int) -> tuple[int, Path | None]:
                    try:
                        return nummer, _textseite(quelle, nummer, sprache, Path(ordner))
                    except SeitenFehler as error:
                        log(f"    Seite ohne Textebene: {error}")
                        return nummer, None

                with ThreadPoolExecutor(max_workers=workers) as pool:
                    for erledigt, (nummer, textpdf) in enumerate(pool.map(arbeit, seiten), start=1):
                        if textpdf is None:
                            fehlseiten.append(nummer)
                        else:
                            with pymupdf.open(textpdf) as textdokument:
                                ueberlagern(pdf[nummer - 1], textdokument)
                            textpdf.unlink(missing_ok=True)
                        if erledigt % 100 == 0:
                            log(f"    {erledigt}/{len(seiten)} Seiten")
            pdf.save(kandidat, garbage=4, deflate=True)
        eingebettet = [nummer for nummer in seiten if nummer not in fehlseiten]
        fehler, kennzahlen = _pruefen(quelle, kandidat, eingebettet, cached)
        info = {
            "seiten": len(eingebettet), "fehlseiten": fehlseiten, "sprache": sprache, "dpi": DPI,
            "vorher_bytes": quelle.stat().st_size, "nachher_bytes": kandidat.stat().st_size,
            "vorher_sha256": doc["sha256"], "dauer_s": round(time.monotonic() - start, 1), "kennzahlen": kennzahlen,
        }
        if not eingebettet:
            fehler.append("keine Seite erkannt")
        if fehler:
            if not dry_run:
                doc["textebene"] = {**info, "status": "qualitaet_nicht_bestanden", "gruende": fehler}
            log(f"    Prüfung nicht bestanden, Original bleibt: {'; '.join(fehler)}")
            return "qualitaet_nicht_bestanden", info
        if dry_run:
            return "trocken_ok", info
        alt, neu = doc["sha256"], file_hash(kandidat)
        if not cache_path(neu).exists() and cache_path(alt).exists():
            shutil.copy2(cache_path(alt), cache_path(neu))
        doc["textebene"] = {**info, "status": "ausstehend", "neu_sha256": neu}
        save_manifest(fach, manifest)
        os.replace(kandidat, quelle)  # ab hier ist das Original ersetzt
        _finalize(fach, manifest, doc, alt, neu)
        return "eingebettet", info
    finally:
        kandidat.unlink(missing_ok=True)


def run(fach: Fach, manifest: dict, match: str | None = None, limit: int | None = None, dry_run: bool = False,
        again: bool = False, workers: int = 6, log=print) -> dict[str, int]:
    """Textebene für alle fertig erkannten und komprimierten PDFs eines Fachs einbetten."""
    recover(fach, manifest, log)
    counts: collections.Counter = collections.Counter()
    todo = [
        doc for doc in manifest["dokumente"]
        if doc["format"] == "pdf" and not doc.get("duplikat_von")
        and (match is None or match.lower() in doc["pfad"].lower())
        and (again or (doc.get("textebene") or {}).get("status") not in FINAL_STATUS)
    ]
    erledigt = 0
    for doc in todo:
        if limit is not None and erledigt >= limit:
            break
        try:
            ergebnis, info = embed_document(fach, manifest, doc, workers, dry_run, log)
        except Exception as error:  # noqa: BLE001 - ein kaputtes PDF darf den Lauf über die anderen nicht stoppen
            if (doc.get("textebene") or {}).get("status") == "ausstehend":
                raise  # Datei schon ersetzt: Journal behalten, der nächste Lauf schließt ab
            ergebnis, info = "fehler", {}
            if not dry_run:
                doc["textebene"] = {"status": "fehler", "meldung": f"{type(error).__name__}: {error}"[:300]}
            log(f"    Fehler bei {doc['pfad']}: {type(error).__name__}: {error}")
        counts[ergebnis] += 1
        if ergebnis in {"eingebettet", "trocken_ok"}:
            erledigt += 1
            log(f"[{fach.name}] {ergebnis}: {Path(doc['pfad']).name}: {info['seiten']} Seiten, "
                f"{info['vorher_bytes'] / 1e6:.1f} -> {info['nachher_bytes'] / 1e6:.1f} MB, "
                f"{info['dauer_s']} s {info['kennzahlen']}")
        if not dry_run:
            save_manifest(fach, manifest)
    return dict(counts)
