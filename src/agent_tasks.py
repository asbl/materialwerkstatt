"""Tasks fuer wiederkehrende Pruefablaeufe: Seitenvorschau und Shortcut-Katalog.

``inv vorschau`` ersetzt die von Hand gebauten Ketten aus ``inv build``, ``pdfinfo``,
``pdftoppm``, ``montage`` und ``inv konventionen``: ein Aufruf baut das Dokument, legt kleine
Seitenbilder und einen Kontaktbogen unter ``build/vorschau/<quellpfad>/`` ab, meldet fast leere
Seiten (moeglicher Ueberlauf) und zeigt die Konventionsbefunde der Quelle.

``inv shortcuts`` zeigt die Markdown-Shortcuts (Modelle, Zeichnungen, Dialoge) aus den verteilten
Katalogdateien an einer Stelle an.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from invoke import task

import project_tasks as _pt

ROOT_DIR = _pt.ROOT_DIR
VORSCHAU_DIR = ROOT_DIR / _pt.BUILD_DIR_NAME / "vorschau"
# Seiten mit weniger Woertern gelten als "fast leer" (typisch: Ueberlauf weniger Zeilen).
FAST_LEER_WOERTER = 25


def _parse_seiten(value: str, anzahl: int) -> list[int]:
    """'2,4-5' -> [2, 4, 5]; leer -> alle Seiten. Ungueltige Seiten werden abgewiesen."""
    if not value.strip():
        return list(range(1, anzahl + 1))
    seiten: set[int] = set()
    for teil in value.split(","):
        teil = teil.strip()
        if not teil:
            continue
        if "-" in teil:
            von, bis = (int(x) for x in teil.split("-", 1))
            seiten.update(range(von, bis + 1))
        else:
            seiten.add(int(teil))
    falsch = sorted(s for s in seiten if not 1 <= s <= anzahl)
    if falsch:
        raise SystemExit(f"Seite(n) {falsch} gibt es nicht; das PDF hat {anzahl} Seite(n).")
    return sorted(seiten)


def _seitenzahl(pdf: Path) -> int:
    info = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True, check=True).stdout
    match = re.search(r"^Pages:\s+(\d+)", info, re.MULTILINE)
    return int(match[1]) if match else 0


def _woerter(pdf: Path, seite: int) -> int:
    text = subprocess.run(["pdftotext", "-f", str(seite), "-l", str(seite), "-layout", str(pdf), "-"],
                          capture_output=True, text=True, check=False).stdout
    return len(text.split())


def _pdf_fuer(source: Path) -> Path:
    key = source.relative_to(ROOT_DIR).as_posix()
    eintrag = _pt._load_build_manifest().get(key) or {}
    if eintrag.get("pdf"):
        pdf = Path(eintrag["pdf"])
        pdf = pdf if pdf.is_absolute() else ROOT_DIR / pdf
        if pdf.is_file():
            return pdf
    kandidaten = sorted((ROOT_DIR / _pt.BUILD_DIR_NAME / _pt.PDF_DIR_NAME / Path(key).parent).glob(f"{source.stem}*.pdf"))
    if kandidaten:
        return kandidaten[0]
    raise SystemExit(f"Kein PDF zu {key} gefunden. Ist der Build durchgelaufen?")


def _alte_bilder_entfernen(ziel: Path, praefix: str) -> None:
    for bild in ziel.glob(f"{praefix}-*.png"):
        bild.unlink()


def _montage(bilder: list[Path], ausgabe: Path, spalten: int) -> bool:
    if not bilder or not shutil.which("montage"):
        return False
    subprocess.run(["montage", "-label", "%t", "-pointsize", "14", "-tile", f"{spalten}x", "-geometry", "+6+6",
                    "-background", "#888888", *map(str, bilder), str(ausgabe)], check=True, capture_output=True)
    return True


@task(
    name="vorschau",
    help={
        "source": "QMD- oder TeX-Quelle (relativ zum Inhaltsordner)",
        "seiten": "Nur diese Seiten, z. B. 2 oder 1,3-4 (Standard: alle)",
        "dpi": "Aufloesung der Seitenbilder (Standard 45; 70-90 fuer Detailblick)",
        "vergleich": "Vorige Vorschau als vorher-N.png behalten und Vorher/Nachher-Bogen erzeugen",
        "neutral": "Öffentliche Variante ohne private Vorlagenmotive prüfen",
        "ohne_build": "Nicht bauen, nur das vorhandene PDF ansehen",
        "alles": "Neubau erzwingen, auch wenn die Quelle unveraendert ist",
        "template_update": "ask, keep oder latest (wie bei inv build)",
    },
)
def vorschau(ctx, source: str, seiten: str = "", dpi: int = 45, vergleich: bool = False, ohne_build: bool = False,
             alles: bool = False, template_update: str = "ask", neutral: bool = False) -> None:
    """Bauen, Seitenbilder + Kontaktbogen erzeugen, fast leere Seiten und Konventionen melden."""
    from material_core.conventions import scan

    source_path = _pt._source_path(source)
    if source_path is None or not source_path.is_file():
        raise SystemExit(f"Quelle nicht gefunden: {source}")
    if not ohne_build:
        _pt.build(ctx, source=str(source_path), alles=alles, template_update=template_update)
    pdf = _pdf_fuer(source_path)
    rel = source_path.relative_to(ROOT_DIR)
    ziel = VORSCHAU_DIR / rel.parent / rel.stem
    if neutral:
        from material_core.publication_assets import public_pdf, needs_neutral
        if ohne_build and needs_neutral(ROOT_DIR, source_path.read_text(encoding="utf-8")):
            pdf = ROOT_DIR / "build/neutral" / rel.with_suffix(".pdf")
        else:
            pdf = public_pdf(ROOT_DIR, source_path, pdf)
        ziel = ziel / "neutral"
    ziel.mkdir(parents=True, exist_ok=True)

    anzahl = _seitenzahl(pdf)
    auswahl = _parse_seiten(seiten, anzahl)
    _alte_bilder_entfernen(ziel, "vorher")
    for bild in sorted(ziel.glob("seite-*.png")):
        if vergleich:
            bild.rename(ziel / bild.name.replace("seite-", "vorher-", 1))
        else:
            bild.unlink()
    bilder: list[Path] = []
    for seite in auswahl:
        stamm = ziel / f"seite-{seite}"
        subprocess.run(["pdftoppm", "-r", str(dpi), "-png", "-f", str(seite), "-l", str(seite), "-singlefile",
                        str(pdf), str(stamm)], check=True)
        bilder.append(stamm.with_suffix(".png"))

    print(f"PDF: {pdf.relative_to(ROOT_DIR) if pdf.is_relative_to(ROOT_DIR) else pdf} ({anzahl} Seite(n))")
    leer = [s for s in range(1, anzahl + 1) if _woerter(pdf, s) < FAST_LEER_WOERTER]
    if leer:
        print(f"! Fast leere Seite(n): {', '.join(map(str, leer))} – möglicher Überlauf oder ungenutzter Platz.")

    uebersicht = ziel / "uebersicht.png"
    uebersicht.unlink(missing_ok=True)
    if _montage(bilder, uebersicht, min(len(bilder), 4)):
        print(f"Kontaktbogen: {uebersicht}")
    if vergleich:
        paare = []
        for bild in bilder:
            vorher = ziel / bild.name.replace("seite-", "vorher-", 1)
            if vorher.is_file():
                paare += [vorher, bild]
        vergleichsbild = ziel / "vergleich.png"
        vergleichsbild.unlink(missing_ok=True)
        if _montage(paare, vergleichsbild, 2):
            print(f"Vorher/Nachher: {vergleichsbild}")
        elif not paare:
            print("Keine vorige Vorschau zum Vergleichen vorhanden (erst ohne --vergleich, dann mit).")
    print("Seiten: " + " ".join(str(bild) for bild in bilder))

    befunde = scan(source_path)
    if befunde:
        print("Konventionen:")
        for _path, line, finding in befunde:
            marker = "!" if finding.level == "warning" else "i"
            print(f"  {rel}:{line}: {marker} [{finding.code}] {finding.title}")
    else:
        print("Konventionen: keine Befunde.")


# --- Shortcut-Katalog -------------------------------------------------------------------------

@dataclass(frozen=True)
class Abschnitt:
    datei: Path
    titel: str
    text: str


def _katalogdateien() -> list[Path]:
    kandidaten = [
        ROOT_DIR / "src" / "support" / "ARITHMETIK-MODELLE.md",
        ROOT_DIR / "src" / "support" / "ALGORITHMEN-MODELLE.md",
        ROOT_DIR / "src" / "support" / "SCHUELERDIALOGE.md",
        _pt.CODE_DIR / "docs" / "klausur-syntax.md",
        _pt.CODE_DIR / "docs" / "rechenfolge-shortcut.md",
    ]
    return [pfad for pfad in kandidaten if pfad.is_file()]


def abschnitte(text: str, datei: Path) -> list[Abschnitt]:
    """Zerlegt eine Markdown-Datei an Ueberschriften der Ebenen 1 bis 3 (ohne Codebloecke)."""
    teile: list[Abschnitt] = []
    titel, zeilen, fence = None, [], False
    for zeile in text.splitlines():
        if zeile.lstrip().startswith(("```", "~~~")):
            fence = not fence
        match = None if fence else re.match(r"#{1,3}\s+(.*)", zeile)
        if match:
            if titel is not None:
                teile.append(Abschnitt(datei, titel, "\n".join(zeilen).strip()))
            titel, zeilen = match[1].strip(), []
        elif titel is not None:
            zeilen.append(zeile)
    if titel is not None:
        teile.append(Abschnitt(datei, titel, "\n".join(zeilen).strip()))
    return teile


# Shortcut-Marker: "[Modell punktefeld | ...]", "[Skizze suchfeld | ...]", "[Koordinatensystem | ...]".
_MARKER = re.compile(r"\[(?:(?:Modell|Zeichnung|Skizze)\s[^\]\n]*|[A-ZÄÖÜ][\wäöüß]+(?:\s[^\]|\n]*)?\s*\|[^\]\n]*)\]")


def marker(text: str) -> list[str]:
    """Erste Beispiele je Shortcut-Art, in Reihenfolge des Auftretens."""
    gesehen: dict[str, str] = {}
    for match in _MARKER.finditer(text):
        art = " ".join(match[0].strip("[]").split("|")[0].split()[:2])
        gesehen.setdefault(art, match[0])
    return list(gesehen.values())


@task(
    name="shortcuts",
    help={"thema": "Suchwort (z. B. punktefeld, malkreuz, graph); ohne Angabe: Übersicht aller Abschnitte"},
)
def shortcuts(_ctx, thema: str = "") -> None:
    """Markdown-Shortcuts aus allen Katalogdateien anzeigen (vor eigenen Grafiken prüfen)."""
    dateien = _katalogdateien()
    if not dateien:
        raise SystemExit("Keine Katalogdateien gefunden.")
    suchwort = thema.strip().lower()
    treffer = 0
    for datei in dateien:
        teile = abschnitte(datei.read_text(encoding="utf-8"), datei)
        if datei.is_relative_to(ROOT_DIR):
            anzeige = datei.relative_to(ROOT_DIR).as_posix()
        else:
            anzeige = "Programm: " + datei.relative_to(_pt.CODE_DIR).as_posix()
        if not suchwort:
            print(f"\n## {anzeige}")
            for teil in teile:
                beispiele = marker(teil.text)[:2]
                print(f"  - {teil.titel}" + (f"  {'  '.join(beispiele)}" if beispiele else ""))
            continue
        for teil in teile:
            if suchwort in teil.titel.lower() or suchwort in teil.text.lower():
                treffer += 1
                print(f"\n### {teil.titel}  ({anzeige})\n{teil.text}")
    if suchwort and not treffer:
        print(f"Kein Abschnitt zu „{thema}“. Ohne Suchwort aufrufen für die Übersicht.")
