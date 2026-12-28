"""Persönliche Förderpläne aus einer Diagnose erzeugen (geschützter Bereich).

Die Eingabe liegt als YAML unter ``foerderempfehlungen/`` und nennt eine
Unterrichtseinheit mit Bausteinen (z. B. die Rechenbausteine hybrid) sowie je
Baustein die Nummern mit Förderbedarf. Aus den Förderblättern der Einheit
werden Abschnittstitel, Materialien und Online-Übungen gelesen. Das Ergebnis
(QMD und optional PDF) bleibt vollständig innerhalb von ``foerderempfehlungen/``
und wird niemals in ``build/``, Git oder den allgemeinen Suchindex geschrieben.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import unicodedata
from pathlib import Path

from ruamel.yaml import YAML

from material_core.filesystem import atomic_write_text
from material_core.metadata import read_metadata


FELDER = frozenset({"schema", "name", "klasse", "schuljahr", "lehrkraft", "fach", "datum", "einheit", "diagnose"})
_UEBERSCHRIFT = re.compile(r"^##\s+(\d+)\s+(.+?)\s*#*\s*$", re.MULTILINE)
_BAUSTEIN_CODE = re.compile(r"^[a-zA-Z]$")


def privater_bereich(root: Path) -> Path:
    return (Path(root) / "foerderempfehlungen").resolve()


def _slug(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", normalized).strip("-")
    return slug or "foerderplan"


def _text(data, field):
    value = data.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} muss nicht leerer Text sein.")
    return value.strip()


def _validate(data, root: Path) -> dict:
    if not isinstance(data, dict):
        raise ValueError("Förderplandatei muss eine YAML-Zuordnung sein.")
    missing = sorted(FELDER - set(data))
    unknown = sorted(set(data) - FELDER)
    if missing:
        raise ValueError("Pflichtfelder fehlen: " + ", ".join(missing))
    if unknown:
        raise ValueError("Unbekannte Felder: " + ", ".join(unknown))
    if type(data["schema"]) is not int or data["schema"] != 1:
        raise ValueError("Förderplan benötigt schema: 1.")
    for field in ("name", "klasse", "schuljahr", "lehrkraft", "fach", "datum", "einheit"):
        value = _text(data, field)
        if field != "einheit" and ("|" in value or "\n" in value or "\r" in value):
            raise ValueError(f"{field} darf kein | oder keinen Zeilenumbruch enthalten.")
    einheit = Path(_text(data, "einheit"))
    if einheit.is_absolute() or ".." in einheit.parts:
        raise ValueError("einheit muss ein relativer Pfad unter unterricht sein.")
    unit = (Path(root) / einheit).resolve()
    if not unit.is_relative_to((Path(root) / "unterricht").resolve()) or not unit.is_dir():
        raise ValueError(f"Unterrichtseinheit nicht gefunden: {einheit}")
    diagnose = data["diagnose"]
    if not isinstance(diagnose, dict) or not diagnose:
        raise ValueError("diagnose muss Bausteine mit Nummernlisten enthalten.")
    result = {}
    for code, numbers in diagnose.items():
        if not isinstance(code, str) or not _BAUSTEIN_CODE.fullmatch(code):
            raise ValueError(f"Ungültiger Baustein-Code: {code!r} (erwartet ein Buchstabe, z. B. a).")
        key = code.lower()
        if key in result:
            raise ValueError(f"Baustein {code!r} ist doppelt angegeben.")
        if not isinstance(numbers, list) or not numbers:
            raise ValueError(f"Baustein {code.upper()}: Nummernliste fehlt oder ist leer.")
        werte = set()
        for number in numbers:
            if type(number) is not int or not 1 <= number <= 99:
                raise ValueError(f"Baustein {code.upper()}: ungültige Aufgabennummer {number!r}.")
            werte.add(number)
        result[key] = sorted(werte)
    return {**data, "diagnose": result}


def lade(datei: Path, root: Path) -> dict:
    """Lädt eine Förderplandatei; sie muss innerhalb von foerderempfehlungen/ liegen."""
    root = Path(root).resolve()
    path = Path(datei)
    if not path.is_absolute():
        path = root / path
    path = path.resolve()
    if not path.is_relative_to(privater_bereich(root)):
        raise ValueError("Schülerdaten müssen innerhalb von foerderempfehlungen/ liegen.")
    try:
        data = YAML(typ="safe").load(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise ValueError(f"Förderplandatei nicht lesbar: {path}") from error
    return _validate(data, root)


def verfuegbare_einheiten(root: Path) -> list[dict]:
    """Einheiten mit Rechenbaustein-Förderblättern und ihre Nummern für die Oberfläche."""
    root = Path(root).resolve()
    basis = root / "unterricht"
    ergebnis = []
    if not basis.is_dir():
        return ergebnis
    for directory, children, files in os.walk(basis):
        parent = Path(directory)
        children[:] = sorted(
            name for name in children
            if not name.startswith(".")
            and name not in {"build", "kurse", "libraries", "node_modules", "assets"}
            and not (parent / name).is_symlink()
        )
        foerderungen = sorted(name for name in files if re.fullmatch(r"[a-z]-.+-foerderung\.qmd", name))
        if not foerderungen:
            continue
        bausteine = []
        for name in foerderungen:
            code = name[0]
            foerder_datei = parent / name
            selbstdiagnosen = [path for path in sorted(parent.glob(f"{code}-*-selbstdiagnose.qmd"))
                               if "nachtest" not in path.name]
            if not selbstdiagnosen:
                continue
            titel = _ftitel(selbstdiagnosen[0]) or _ftitel(foerder_datei) or f"Baustein {code.upper()}"
            titel = re.split(r"\s+[–-]\s+", titel, maxsplit=1)[0].strip() or f"Baustein {code.upper()}"
            bausteine.append({
                "code": code,
                "titel": titel,
                "nummern": [{"nummer": number, "titel": title}
                            for number, title in sorted(_abschnitte(foerder_datei).items())],
            })
        if not bausteine:
            continue
        einheit_titel = ""
        manifest = parent / "einheit.yaml"
        if manifest.is_file():
            try:
                daten = YAML(typ="safe").load(manifest.read_text(encoding="utf-8"))
                if isinstance(daten, dict) and isinstance(daten.get("titel"), str):
                    einheit_titel = daten["titel"].strip()
            except (OSError, ValueError):
                pass
        ergebnis.append({
            "einheit": parent.relative_to(root).as_posix(),
            "titel": einheit_titel or parent.name,
            "bausteine": bausteine,
        })
    return sorted(ergebnis, key=lambda item: (item["einheit"], item["titel"]))


def datei_pfad(root: Path, name: str, typ: str = "pdf") -> Path:
    """Sicherer Zugriff auf eine erzeugte Förderplandatei (nur foerderempfehlungen/foerderplaene)."""
    if typ not in {"pdf", "qmd"} or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name or ""):
        raise ValueError("Ungültiger Dateiname.")
    ziel = (privater_bereich(root) / "foerderplaene" / f"{name}.{typ}").resolve()
    if not ziel.is_relative_to((privater_bereich(root) / "foerderplaene").resolve()) or not ziel.is_file():
        raise ValueError("Datei nicht gefunden.")
    return ziel


def _ftitel(path: Path) -> str:
    try:
        meta = read_metadata(path.read_text(encoding="utf-8"))
        value = meta.get("title")
        return str(value).strip() if isinstance(value, str) else ""
    except (OSError, ValueError, UnicodeError):
        return ""


def _abschnitte(path: Path) -> dict[int, str]:
    text = path.read_text(encoding="utf-8")
    result = {}
    for number, title in _UEBERSCHRIFT.findall(text):
        result.setdefault(int(number), title.strip())
    return result


def _baustein(unit: Path, code: str, numbers: list[int]) -> tuple[str, list[str], list[str]]:
    foerder_dateien = sorted(unit.glob(f"{code}-*-foerderung.qmd"))
    if len(foerder_dateien) != 1:
        raise ValueError(f"Baustein {code.upper()}: Förderblatt nicht eindeutig gefunden.")
    foerder_datei = foerder_dateien[0]
    selbstdiagnosen = [path for path in sorted(unit.glob(f"{code}-*-selbstdiagnose.qmd"))
                       if "nachtest" not in path.name]
    if not selbstdiagnosen:
        raise ValueError(f"Baustein {code.upper()}: Selbstdiagnose nicht gefunden.")
    titel = _ftitel(selbstdiagnosen[0]) or _ftitel(foerder_datei) or f"Baustein {code.upper()}"
    titel = re.split(r"\s+[–-]\s+", titel, maxsplit=1)[0].strip() or f"Baustein {code.upper()}"
    abschnitte = _abschnitte(foerder_datei)
    fehlend = [number for number in numbers if number not in abschnitte]
    if fehlend:
        raise ValueError(
            f"Baustein {code.upper()}: Nummer {', '.join(map(str, fehlend))} im Förderblatt nicht gefunden.")
    foerder_titel = _ftitel(foerder_datei) or f"Förderung {code.upper()}"
    materialien = [f"{foerder_titel} ({', '.join(f'Nr. {number}' for number in numbers)})"]
    test_dateien = [path for path in sorted(unit.glob(f"{code}-*-selbstdiagnose.test.yaml"))
                    if "nachtest" not in path.name]
    if test_dateien:
        try:
            daten = YAML(typ="safe").load(test_dateien[0].read_text(encoding="utf-8")) or {}
        except (OSError, ValueError):
            daten = {}
        ueben = daten.get("ueben") if isinstance(daten, dict) else None
        if isinstance(ueben, dict):
            online = []
            for number in numbers:
                eintrag = ueben.get(number, ueben.get(str(number)))
                if isinstance(eintrag, dict) and eintrag.get("app"):
                    teile = [str(eintrag["app"])]
                    details = [str(eintrag[key]) for key in ("modus", "stufe") if eintrag.get(key) is not None]
                    if details:
                        teile.append("(" + ", ".join(details) + ")")
                    online.append(f"Nr. {number}: " + " ".join(teile))
            if online:
                materialien.append("Online-Übungen: " + " · ".join(online))
    beschreibung = ", ".join(f"Nr. {number} {abschnitte[number]}" for number in numbers)
    return titel, [beschreibung], materialien


def _zelle(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


def erstelle_qmd(data: dict, root: Path) -> str:
    """Erzeugt den Förderplan als QMD-Text (ohne Dateien zu schreiben)."""
    root = Path(root).resolve()
    data = _validate(data, root)
    unit = (root / data["einheit"]).resolve()
    name = data["name"].strip()
    zeilen = [
        "---",
        f"title: {json.dumps('Förderplan ' + name, ensure_ascii=False)}",
        "lang: de",
        "format:",
        "  typst:",
        "    template: foerderplan-template.typst",
        f"    output-file: {_dateiname(data)}.pdf",
        "tags:",
        "- organisation",
        "- Fördermaterial",
        "---",
        "",
        f"[Förderplan-Kopf: {name} | {data['klasse'].strip()} | {data['schuljahr'].strip()} | "
        f"{data['lehrkraft'].strip()} | {data['fach'].strip()} | {data['datum'].strip()}]",
        "",
    ]
    for code in sorted(data["diagnose"]):
        numbers = data["diagnose"][code]
        titel, beschreibungen, materialien = _baustein(unit, code, numbers)
        zeilen += [
            f"[Förderbereich: {titel}]",
            "",
            "| Ist-Stand | eigene Maßnahmen | Materialien |",
            "|---|---|---|",
            f"| {_zelle(name)} hat Förderbedarf bei {_zelle(beschreibungen[0])}. | "
            f"{_zelle(name)} bearbeitet die Förderaufgaben zu den Nummern {', '.join(map(str, numbers))} "
            f"und nutzt die zugehörigen Online-Übungen. | {_zelle(' · '.join(materialien))} |",
            "",
            "[/Förderbereich]",
            "",
        ]
    zeilen += [
        "[Förderbereich: Weiterarbeit]",
        "",
        "| Worauf geachtet werden sollte | Woran erkennbar | Zuständigkeit |",
        "|---|---|---|",
        "| Die vereinbarten Lern- und Arbeitsmaßnahmen werden fortgeführt. | "
        "Hausaufgabenheft, Heftführung, bearbeitete Materialien und alte Übungen liegen regelmäßig vor. | "
        "Schüler/in und Erziehungsberechtigte. |",
        "",
        "[/Förderbereich]",
        "",
        "[Unterschriften]",
        "",
    ]
    return "\n".join(zeilen)


def _dateiname(data: dict) -> str:
    return f"{_slug(data['datum'])}-{_slug(data['name'])}"


def _rendere_pdf(text: str, ziel: Path, root: Path) -> None:
    from material_core.builds import BuildService

    private = privater_bereich(root)
    private.mkdir(mode=0o700, parents=True, exist_ok=True)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    logo = root / "foerderempfehlungen/foerderplaene/assets/cws-logo.png"
    if not logo.is_file():
        raise ValueError("Logo für den Förderplan fehlt: foerderempfehlungen/foerderplaene/assets/cws-logo.png")
    with tempfile.TemporaryDirectory(prefix=".foerderplan-", dir=private) as tmp:
        tmp_path = Path(tmp)
        (tmp_path / "assets").mkdir()
        shutil.copy2(logo, tmp_path / "assets/cws-logo.png")
        source = tmp_path / "plan.qmd"
        source.write_text(text, encoding="utf-8")
        os.chmod(source, 0o600)
        service = BuildService(tmp_path, subprocess.run)
        result = service.build_document(source)
        if result.returncode != 0 or result.pdf_path is None or not Path(result.pdf_path).is_file():
            detail = (result.stdout or "").strip()[-2000:]
            raise ValueError("Förderplan-PDF konnte nicht gerendert werden." + (f": {detail}" if detail else ""))
        temporary = ziel.with_name(f".{ziel.name}.tmp")
        shutil.move(str(result.pdf_path), temporary)
        os.chmod(temporary, 0o600)
        temporary.replace(ziel)


def schreibe(data: dict, root: Path, *, pdf: bool = False) -> dict[str, Path]:
    """Schreibt QMD (immer) und optional PDF unter foerderempfehlungen/foerderplaene/."""
    root = Path(root).resolve()
    data = _validate(data, root)
    text = erstelle_qmd(data, root)
    private = privater_bereich(root)
    private.mkdir(mode=0o700, parents=True, exist_ok=True)
    zielordner = private / "foerderplaene"
    zielordner.mkdir(parents=True, exist_ok=True)
    stamm = _dateiname(data)
    qmd = zielordner / f"{stamm}.qmd"
    atomic_write_text(qmd, text, mode=0o600)
    ergebnis = {"qmd": qmd}
    if pdf:
        ziel = zielordner / f"{stamm}.pdf"
        _rendere_pdf(text, ziel, root)
        ergebnis["pdf"] = ziel
    return ergebnis
