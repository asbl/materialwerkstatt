"""PDF- und Bild-Bestand erschliessen: Dateien aus dem _eingang in die Wissensbasis verschieben.

erschliessen() legt eine PDF- oder Bilddatei unter ``wissen/<ziel>/`` ab und
verzeichnet sie in einem gemeinsamen SHA-256-Manifest. Identische Dateien
werden nur einmal erschlossen und gespeichert -- auch wenn sie unter anderem
Namen oder fuer einen anderen Zweck (Arbeitsblatt-PDF, einzelnes Aufgabenbild)
erneut importiert werden.
verlinse_import_pdf() ersetzt in einer QMD die ``material.import.source``-
Referenz auf die geloeschte DOCX-Quelle durch ``material.import.source-pdf``
mit dem Pfad des erschlossenen PDFs.
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from material_core.filesystem import atomic_write_text
from material_core.metadata import split_frontmatter
from material_core import workspace
from material_core.pdf_sources import MANIFEST_NAME, WISSEN_DIR_NAME, manifest_pfad, read_manifest


ROOT_DIR = workspace.root()
ORIGINAL_SUFFIX = "-original"
ERLAUBTE_SUFFIXE = {".pdf", ".png", ".jpg", ".jpeg"}

STATUS_ERSCHLOSSEN = "erschlossen"
STATUS_DUPLIKAT = "duplikat"
STATUS_TROCKEN = "trocken"


@dataclass(frozen=True)
class ErschliessungErgebnis:
    quelle: Path
    ziel: Path | None
    status: str
    pruefsumme: str
    duplikat_von: Path | None = None


def manifest_laden(root: Path) -> dict:
    return read_manifest(manifest_pfad(root), missing_ok=True)


def manifest_speichern(root: Path, daten: dict) -> None:
    pfad = manifest_pfad(root)
    atomic_write_text(
        pfad,
        json.dumps(daten, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )


@contextlib.contextmanager
def _manifest_lock(root: Path):
    """Exklusiver Dateilock um Laden+Aendern+Speichern des Manifests.

    Schuetzt den Lese-Aendern-Schreiben-Zyklus auch gegen ein zeitgleiches
    ``erschliessen()`` aus einem anderen Prozess (z. B. `inv pdf-erschliessen`
    in einem Terminal, waehrend die Material-UI laeuft) -- ``runtime.documents.lock``
    in der Material-UI schuetzt nur innerhalb des eigenen Prozesses. Liegt bewusst
    unter ``.material-ui/`` statt unter ``wissen/``, damit ein `trocken=True`-Aufruf
    (der garantiert nichts auf der Platte anlegt) nicht als Nebenwirkung schon den
    wissen/-Ordner erzeugt.
    """
    lock_pfad = root / ".material-ui" / "pdf-erschliessung.lock"
    lock_pfad.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_pfad, "w", encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def pruefsumme(pfad: Path) -> str:
    sha = hashlib.sha256()
    with pfad.open("rb") as datei:
        for block in iter(lambda: datei.read(1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def ziel_name(quelle: Path) -> str:
    if quelle.stem.endswith(ORIGINAL_SUFFIX):
        return f"{quelle.stem[: -len(ORIGINAL_SUFFIX)]}{quelle.suffix}"
    return quelle.name


def _ziel_pfad(root: Path, ziel_rel: str, quelle: Path) -> Path:
    ziel_rel = ziel_rel.strip().strip("/")
    teile = [teil for teil in ziel_rel.split("/") if teil]
    if not teile or any(teil in {"..", "."} or teil.startswith(".") for teil in teile):
        raise ValueError(f"Ungueltiger Zielordner unter wissen/: {ziel_rel!r}")
    return root / WISSEN_DIR_NAME / Path(*teile) / ziel_name(quelle)


def erschliessen(
    quelle: Path,
    ziel_rel: str,
    *,
    root: Path = ROOT_DIR,
    trocken: bool = False,
) -> ErschliessungErgebnis:
    """PDF oder Bild nach wissen/<ziel_rel>/ verschieben; Dubletten nur einmal speichern."""
    quelle = quelle.resolve()
    root = root.resolve()
    if quelle.suffix.lower() not in ERLAUBTE_SUFFIXE or not quelle.is_file():
        raise FileNotFoundError(f"Keine vorhandene PDF- oder Bilddatei: {quelle}")
    with _manifest_lock(root):
        daten = manifest_laden(root)
        summe = pruefsumme(quelle)
        eintrag = daten["eintraege"].get(summe)
        if eintrag:
            vorhandener = root / WISSEN_DIR_NAME / eintrag["pfad"]
            return ErschliessungErgebnis(quelle, None, STATUS_DUPLIKAT, summe, vorhandener)
        ziel = _ziel_pfad(root, ziel_rel, quelle)
        if trocken:
            return ErschliessungErgebnis(quelle, ziel, STATUS_TROCKEN, summe)
        if ziel.exists():
            raise FileExistsError(
                f"{ziel} existiert bereits mit anderem Inhalt (Pruefsumme {summe[:12]})."
            )
        ziel.parent.mkdir(parents=True, exist_ok=True)
        quelle.replace(ziel)
        daten["eintraege"][summe] = {
            "pfad": ziel.relative_to(root / WISSEN_DIR_NAME).as_posix(),
            "erschlossen": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        manifest_speichern(root, daten)
        return ErschliessungErgebnis(quelle, ziel, STATUS_ERSCHLOSSEN, summe)


_QUELLE_MUSTER = re.compile(r"(?m)^(\s+)source:\s*_eingang/onlyoffice/.*\.docx[^\S\r\n]*$")
_INCLUDEPDF_MUSTER = re.compile(r"(\\includepdf\[[^\]]*\]\{)([^}]*-original\.pdf)(\})")


def verlinse_import_pdf(qmd_pfad: Path, pdf_pfad: str, *, root: Path = ROOT_DIR) -> Path:
    """Ersetzt material.import.source (DOCX) durch source-pdf mit dem PDF-Pfad.

    Im pdfpages-Modus wird zusaetzlich der \\includepdf-Verweis im Dokumentkoerper
    auf den neuen PDF-Standort umgebogen.
    """
    qmd_pfad = qmd_pfad.resolve()
    text = qmd_pfad.read_text(encoding="utf-8")
    parts = split_frontmatter(text)
    if parts is None:
        raise ValueError(f"Kein YAML-Frontmatter: {qmd_pfad}")
    if "\r\n" in parts.header:
        raise ValueError(f"CRLF-Zeilenenden nicht unterstuetzt: {qmd_pfad}")
    neuer_header, treffer = _QUELLE_MUSTER.subn(rf"\g<1>source-pdf: {pdf_pfad}", parts.header)
    if treffer != 1:
        raise ValueError(
            f"Erwartete genau eine importierte DOCX-Quelle in {qmd_pfad}, gefunden: {treffer}"
        )
    body = parts.body
    if _INCLUDEPDF_MUSTER.search(body):
        relativ = os.path.relpath((root / pdf_pfad).resolve(), qmd_pfad.parent)
        # Mehrteilige Arbeitsblätter setzen je Seitenbereich einen \\includepdf-Verweis; nach dem
        # Erschließen ist der Staging-Ordner leer, also müssen alle auf den neuen Ort zeigen.
        body = _INCLUDEPDF_MUSTER.sub(lambda m: m.group(1) + relativ + m.group(3), body)
    atomic_write_text(qmd_pfad, parts.prefix + neuer_header + parts.closing + body)
    return qmd_pfad


OCR_FORMATE = {"pdf": "seite", "image": "bild"}
# Arbeitsblätter und Kopiervorlagen werden gedruckt; dasselbe Profil wie in der Wissensbasis.
KOMPRESSION_PROFIL = "drucken"


def _dokument(summe: str, eintrag: dict) -> dict:
    """Eintrag des Erschließungsmanifests als Dokument der Wissensbasis-Werkzeuge."""
    endung = Path(eintrag["pfad"]).suffix.lower()
    return {
        "sha256": summe,
        "id": summe[:12],
        "pfad": f"{WISSEN_DIR_NAME}/{eintrag['pfad']}",
        "format": "pdf" if endung == ".pdf" else "image",
        "text": dict(eintrag.get("text") or {}),
        "komprimierung": dict(eintrag.get("komprimierung") or {}),
    }


def _seiten(summe: str, dokument: dict, log=print) -> list[dict]:
    """Seitentexte aus dem Zwischenspeicher; fehlt er, einmal auslesen und ablegen."""
    from wissensbasis import extract

    seiten = extract.load_pages(summe)
    if seiten:
        return seiten
    ergebnis = extract.extract_text(dokument["pfad"], dokument["format"])
    if "fehler" in ergebnis:
        log(f"  Text nicht lesbar: {dokument['pfad']}: {ergebnis['fehler']}")
        return []
    seiten = [{"p": nummer, "t": text} for nummer, text in enumerate(ergebnis["seiten"], start=1)]
    extract.save_pages(summe, seiten)
    return seiten


def _kompression_uebernehmen(daten: dict, alt: str, neu: str, eintrag: dict, info: dict) -> None:
    """Eintrag auf die Prüfsumme der verkleinerten Datei umziehen; der Pfad bleibt gleich."""
    daten["eintraege"].pop(alt, None)
    eintrag["komprimierung"] = info
    daten["eintraege"][neu] = eintrag


def _ausstehende_kompression(daten: dict, root: Path, log=print) -> int:
    """Nach einem Abbruch zwischen Ersetzen und Manifest den Eintrag nachziehen.

    Ist die Datei schon ersetzt, wandert der Eintrag auf die vorgemerkte Prüfsumme.
    Sonst wurde nichts ersetzt und der Vermerk wird verworfen, damit der nächste
    Lauf die Datei neu bearbeitet.
    """
    from wissensbasis import extract

    nachgezogen = 0
    for summe, eintrag in list(daten["eintraege"].items()):
        info = eintrag.get("komprimierung") or {}
        if info.get("status") != "ausstehend":
            continue
        vorgemerkt = info.get("neu_sha256")
        datei = root / WISSEN_DIR_NAME / eintrag["pfad"]
        if vorgemerkt and datei.is_file() and pruefsumme(datei) == vorgemerkt:
            alter_cache, neuer_cache = extract.cache_path(summe), extract.cache_path(vorgemerkt)
            if alter_cache.exists() and not neuer_cache.exists():
                alter_cache.replace(neuer_cache)
            info.update(status="komprimiert")
            info.pop("neu_sha256", None)
            eintrag["komprimierung"] = info
            daten["eintraege"].pop(summe, None)
            daten["eintraege"][vorgemerkt] = eintrag
            nachgezogen += 1
            log(f"  nachgezogen: {eintrag['pfad']}")
        else:
            eintrag.pop("komprimierung", None)
    return nachgezogen


def _offene_ocr_seiten(seiten: list[dict]) -> int:
    """Seiten ohne brauchbaren Text, die noch nicht erkannt wurden oder deren Erkennung scheiterte."""
    from wissensbasis import extract

    return sum(
        1 for seite in seiten
        if len(seite["t"].strip()) < extract.EMPTY_PAGE_CHARS and (not seite.get("ocr") or seite.get("fehler"))
    )


def ocr_erschlossene(root: Path = ROOT_DIR, match: str | None = None, limit: int | None = None,
                     log=print) -> dict:
    """Scans unter wissen/ erkennen, die keine brauchbare Textebene haben.

    Die Texte landen im gemeinsamen Zwischenspeicher der Wissensbasis
    (``wissen/.cache/text/<prüfsumme>.jsonl``), damit Materialindex und Suche sie
    ohne zweite Erkennung lesen. Der Stand steht im Erschließungsmanifest, ein
    abgebrochener Lauf setzt dort wieder auf.
    """
    from collections import Counter

    from wissensbasis import extract

    zaehler: Counter = Counter()
    with _manifest_lock(root):
        daten = manifest_laden(root)
        for summe, eintrag in sorted(daten["eintraege"].items()):
            if match and match.lower() not in eintrag["pfad"].lower():
                continue
            dokument = _dokument(summe, eintrag)
            if dokument["format"] not in OCR_FORMATE:
                zaehler["kein_scan"] += 1
                continue
            datei = root / dokument["pfad"]
            if not datei.is_file():
                zaehler["fehlt"] += 1
                log(f"  Datei fehlt: {dokument['pfad']}")
                continue
            seiten = _seiten(summe, dokument, log)
            if not seiten:
                zaehler["nicht_lesbar"] += 1
                continue
            dokument["text"] = extract.text_status(dokument["format"], seiten, OCR_FORMATE[dokument["format"]])
            if dokument["text"]["status"] != "needs_ocr" and not _offene_ocr_seiten(seiten):
                eintrag["text"] = dokument["text"]
                zaehler["text_vorhanden"] += 1
                continue
            if limit is not None and zaehler["erkannt"] >= limit:
                zaehler["offen"] += 1
                continue
            log(f"  OCR: {eintrag['pfad']}")
            extract.ocr_document(dokument, log=log)
            eintrag["text"] = dokument["text"]
            zaehler["erkannt"] += 1
            manifest_speichern(root, daten)
        manifest_speichern(root, daten)
    return dict(zaehler)


def komprimiere_erschlossene(root: Path = ROOT_DIR, match: str | None = None, limit: int | None = None,
                             trocken: bool = False, erneut: bool = False, log=print) -> dict:
    """Erschlossene PDFs verkleinern, Qualität prüfen und die Prüfsumme umziehen.

    Gleiche Profile und Prüfschwellen wie ``inv wissen-komprimieren``: Die Datei
    wird erst ersetzt, wenn Seitenzahl, Textebene, erkannter Text und das
    Seitenbild übereinstimmen. Nach dem Ersetzen wandert der Manifesteintrag auf
    die neue Prüfsumme, damit die Dublettenprüfung weiter greift.
    """
    from collections import Counter

    from wissensbasis import extract, komprimieren

    profil = komprimieren.DEFAULT_PROFILES[KOMPRESSION_PROFIL]
    einstellungen = komprimieren.Settings(profile=dict(komprimieren.DEFAULT_PROFILES))
    zaehler: Counter = Counter()
    gespart = 0
    with _manifest_lock(root):
        daten = manifest_laden(root)
        if _ausstehende_kompression(daten, root, log):
            manifest_speichern(root, daten)
        for summe, eintrag in sorted(daten["eintraege"].items()):
            if match and match.lower() not in eintrag["pfad"].lower():
                continue
            dokument = _dokument(summe, eintrag)
            if dokument["format"] != "pdf":
                # Bilder werden nicht verkleinert; ohne Zähler sähen sie wie offene
                # Kandidaten aus, obwohl für sie nichts zu tun ist.
                zaehler["kein_pdf"] += 1
                continue
            datei = root / dokument["pfad"]
            if not datei.is_file():
                zaehler["fehlt"] += 1
                continue
            if not erneut and dokument["komprimierung"].get("status") in komprimieren.FINAL_STATUS:
                continue
            dokument["groesse"] = datei.stat().st_size
            dokument["text"] = dokument["text"] or {"status": "ok"}
            belege: dict = {}
            grund = komprimieren.skip_reason(dokument, einstellungen, profil, belege)
            if grund:
                eintrag["komprimierung"] = {"status": grund, **belege}
                zaehler[grund] += 1
                manifest_speichern(root, daten)
                continue
            if limit is not None and zaehler["geprueft"] >= limit:
                zaehler["offen"] += 1
                continue
            # Bei einem Lauf ueber Hunderte Dateien ist sonst stundenlang nicht zu
            # sehen, woran der Lauf gerade arbeitet.
            log(f"  pruefe: {datei.name} ({dokument['groesse'] / 1e6:.0f} MB)")
            zwischen = datei.with_name(f".komprimiert-{datei.name}")
            beginn = time.monotonic()
            try:
                blockinfo = komprimieren.ghostscript(datei, zwischen, profil) or {}
            except Exception as fehler:  # noqa: BLE001 - eine kaputte Datei darf den Lauf nicht beenden
                zwischen.unlink(missing_ok=True)
                eintrag["komprimierung"] = {"status": "fehler", "grund": komprimieren.fehlerart(fehler),
                                            "dauer_s": round(time.monotonic() - beginn, 1),
                                            "meldung": f"{type(fehler).__name__}: {fehler}"[:300]}
                zaehler["fehler"] += 1
                log(f"  Fehler bei {eintrag['pfad']}: {fehler}")
                manifest_speichern(root, daten)
                continue
            dauer = round(time.monotonic() - beginn, 1)
            if not zwischen.is_file():
                # Ghostscript kann ohne Fehlercode nichts schreiben (etwa wenn die
                # Zieldatei währenddessen verschwindet); die Quelle bleibt unberührt.
                eintrag["komprimierung"] = {"status": "fehler", "grund": "defekt", "dauer_s": dauer,
                                            "meldung": "keine Ausgabedatei"}
                zaehler["fehler"] += 1
                log(f"  Ohne Ergebnis: {eintrag['pfad']}")
                manifest_speichern(root, daten)
                continue
            zaehler["geprueft"] += 1
            nachher = zwischen.stat().st_size
            if nachher >= dokument["groesse"] * (1 - einstellungen.mindest_ersparnis):
                zwischen.unlink(missing_ok=True)
                eintrag["komprimierung"] = {"status": "nicht_lohnend", "vorher_bytes": dokument["groesse"],
                                            "nachher_bytes": nachher, "dauer_s": dauer, **blockinfo}
                zaehler["nicht_lohnend"] += 1
                manifest_speichern(root, daten)
                continue
            fehler, kennzahlen = komprimieren.quality_report(
                datei, zwischen, _seiten(summe, dokument, log), einstellungen.gates)
            if fehler:
                zwischen.unlink(missing_ok=True)
                eintrag["komprimierung"] = {"status": "qualitaet_nicht_bestanden", "meldungen": fehler[:3],
                                            "dauer_s": dauer, **blockinfo, "kennzahlen": kennzahlen}
                zaehler["qualitaet_nicht_bestanden"] += 1
                log(f"  Qualität nicht bestanden: {eintrag['pfad']}: {'; '.join(fehler[:2])}")
                manifest_speichern(root, daten)
                continue
            info = {"status": "komprimiert", "vorher_bytes": dokument["groesse"], "nachher_bytes": nachher,
                    "profil": KOMPRESSION_PROFIL, "dpi": profil.dpi, "dauer_s": dauer, **blockinfo,
                    "kennzahlen": kennzahlen}
            if trocken:
                # Nicht als erledigt vermerken: ein Trockenlauf ersetzt keine Datei.
                zwischen.unlink(missing_ok=True)
                eintrag["komprimierung"] = {**info, "status": "trocken_ok"}
                zaehler["trocken_ok"] += 1
                gespart += dokument["groesse"] - nachher
                continue
            neue_summe = pruefsumme(zwischen)
            # Vor dem Ersetzen vermerken, wohin der Eintrag wandern soll: Ein Abbruch
            # dazwischen ließe sonst eine Datei zurück, deren Prüfsumme das Manifest
            # nicht kennt — die Dublettenprüfung fände sie nie wieder.
            eintrag["komprimierung"] = {**info, "status": "ausstehend", "neu_sha256": neue_summe}
            manifest_speichern(root, daten)
            zwischen.replace(datei)
            alter_cache, neuer_cache = extract.cache_path(summe), extract.cache_path(neue_summe)
            if alter_cache.exists() and not neuer_cache.exists():
                alter_cache.replace(neuer_cache)
            _kompression_uebernehmen(daten, summe, neue_summe, eintrag, info)
            manifest_speichern(root, daten)
            zaehler["komprimiert"] += 1
            gespart += dokument["groesse"] - nachher
            log(f"  komprimiert: {Path(eintrag['pfad']).name}: {dokument['groesse'] / 1e6:.1f} -> "
                f"{nachher / 1e6:.1f} MB ({profil.dpi} dpi)")
        manifest_speichern(root, daten)
    zaehler["gespart_mb"] = round(gespart / 1e6)
    return dict(zaehler)
