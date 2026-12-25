"""Selbstdiagnosebogen als Quelle: Nummern, Ich-kann-Sätze, Beispielaufgaben und der Kompetenztest dazu.

Alles, was die Lernansicht zu einer Nummer zeigt, stammt aus dem Bogen selbst. Liegt neben `<bogen>.qmd`
eine Datei `<bogen>.test.yaml`, entsteht daraus der Kompetenztest `tests/<name>.json` (Inhaltstyp
`classroom.test/1`, beschrieben in classroom_core/docs/kompetenztest.md). Das Format prüft der Server beim
Paketcheck. Hier wird nur geprüft, ob Test und Bogen zusammenpassen.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from ruamel.yaml import YAML

from . import kopfuebung
from .klartext import klartext

_ZEILE = re.compile(r"^\|\s*(\d{1,3})\s*\|(.+)\|\s*$", re.M)
_KOPF = re.compile(r"^##\s+(\d{1,3})(?:\s+und\s+\d{1,3})?\s+(.+?)\s*$", re.M)
_KOMPETENZ = re.compile(r"^:::+\s*\{\.kompetenz[^}]*\}\s*\n(.+?)\n:::+\s*$", re.M | re.S)
_GRAFIK = re.compile(r"\[[A-ZÄÖÜ][^\[\]]*?\\?\|[^\[\]]*\]")


def _klar(text: str) -> str:
    """Klartext, in dem Code wie `__init__` seine Unterstriche behält."""
    geschuetzt = re.sub(r"`[^`]*`", lambda m: m[0].replace("_", "\0"), text)
    return klartext(geschuetzt).replace("\0", "_")


def _satz(text: str) -> str:
    return re.sub(r"^(\.\.\.|…)\s*", "", _klar(text)).strip()


def _beispiel(text: str) -> str:
    """Beispielaufgabe als Klartext. Eine Abbildung bleibt im Bogen."""
    ohne = _GRAFIK.sub("", text)
    ohne = re.sub(r"`([^`]*)`\{=\w+\}", r"\1", ohne)          # Rohtext für Typst, z. B. Anführungszeichen
    ohne = re.sub(r"\s*\\q?quad\s*", ", ", ohne)
    satz = _klar(ohne)
    return (satz + " (Abbildung im Bogen)" if ohne and _GRAFIK.search(text) else satz)[:1000]


def eintraege(text) -> list[dict]:
    """[{"nr", "text", "beispiel"?, "kompetenzen"?}] in der Reihenfolge des Bogens, jede Nummer einmal.

    Kompakter Bogen: Tabellenzeile `| 3 | … Ich-kann-Satz | Beispielaufgabe | ○ | ○ |`.
    Bogen mit Abschnitten: `## 3 Thema` mit den Ich-kann-Sätzen aus `::: {.kompetenz}`."""
    body = str(text or "")
    if body.startswith("---"):
        ende = body.find("\n---", 3)
        body = body[ende + 4:] if ende >= 0 else body
    out, gesehen = [], set()

    def aufnehmen(nr, satz, **angaben):
        if nr not in gesehen:
            gesehen.add(nr)
            out.append({"nr": nr, "text": satz[:300], **{k: v for k, v in angaben.items() if v}})

    for zeile in _ZEILE.finditer(body):
        zellen = [z.strip() for z in re.split(r"(?<!\\)\|", zeile[2])]
        # Bögen haben nach Nummer und Satz eine Beispielspalte und zwei oder drei Kreuzspalten.
        aufnehmen(zeile[1], _satz(zellen[0]), beispiel=_beispiel(zellen[1]) if len(zellen) >= 4 else "")
    if out:
        return out
    koepfe = list(_KOPF.finditer(body))
    for i, kopf in enumerate(koepfe):
        abschnitt = body[kopf.end():koepfe[i + 1].start() if i + 1 < len(koepfe) else len(body)]
        aufnehmen(kopf[1], _satz(kopf[2]), kompetenzen=[_satz(m[1])[:300] for m in _KOMPETENZ.finditer(abschnitt)])
    return out


def test_name(einheit: str, name: str) -> str:
    """Stabiler Dateiname aus Einheit und Bogen."""
    text = "/".join([*einheit.split("/")[-2:], Path(name).stem]).lower()
    for alt, neu in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        text = text.replace(alt, neu)
    slug = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return slug if len(slug) <= 80 else f"{slug[:71].rstrip('-')}-{hashlib.sha256(text.encode()).hexdigest()[:8]}"


def kompetenztest(quelle: dict, items: list[dict], datei: str) -> dict:
    """Testdatei `classroom.test/1`: Aufgaben aus der YAML-Datei, Titel, Sätze und Tipps vom Bogen."""
    nummern = quelle.get("nummern") if isinstance(quelle, dict) else None
    if not isinstance(nummern, dict) or not nummern or not isinstance(quelle.get("titel"), str):
        raise ValueError(f"{datei}: `titel` und `nummern` erwartet.")
    aufgaben = {str(nr): liste for nr, liste in nummern.items()}
    ueben = {str(nr): wert for nr, wert in (quelle.get("ueben") or {}).items()} \
        if isinstance(quelle.get("ueben"), dict) else {}
    bogen_nummern = {it["nr"] for it in items}
    unbekannt = aufgaben.keys() - bogen_nummern
    if unbekannt:
        raise ValueError(f"{datei}: Nummern fehlen im Bogen: {', '.join(sorted(unbekannt))}")
    fehlend = bogen_nummern - aufgaben.keys()
    if fehlend:
        raise ValueError(f"{datei}: Nummern ohne Aufgaben: {', '.join(sorted(fehlend))}")
    if any(not isinstance(liste, list) or not liste for liste in aufgaben.values()):
        raise ValueError(f"{datei}: Jede Nummer braucht mindestens eine Aufgabe.")
    if ueben.keys() - bogen_nummern:
        raise ValueError(f"{datei}: Übungsverweise für unbekannte Nummern: "
                         f"{', '.join(sorted(ueben.keys() - bogen_nummern))}")
    for nr, wert in ueben.items():
        if not isinstance(wert, dict) or set(wert) != {"app", "modus", "stufe"}:
            raise ValueError(f"{datei}, Nr. {nr}: `ueben` braucht app, modus und stufe.")
    kompetenzen = []
    for it in items:
        saetze, benutzt, liste = it.get("kompetenzen") or [], set(), []
        for aufgabe in aufgaben[it["nr"]] or []:
            aufgabe = dict(aufgabe)
            nummer = aufgabe.pop("kompetenz", None)
            if nummer is not None:
                if type(nummer) is not int or not 1 <= nummer <= len(saetze):
                    raise ValueError(f"{datei}, Nr. {it['nr']}: Kompetenz {nummer} fehlt im Bogen.")
                benutzt.add(nummer)
                aufgabe["kompetenz"] = saetze[nummer - 1]
            liste.append(aufgabe)
        fehlt = set(range(1, len(saetze) + 1)) - benutzt
        if fehlt:
            raise ValueError(f"{datei}, Nr. {it['nr']}: Keine Aufgabe zu „{saetze[min(fehlt) - 1]}“")
        kompetenzen.append({"id": it["nr"], "titel": it["text"], "aufgaben": liste,
                            **({"tipp": it["tipp"]} if it.get("tipp") else {}),
                            **({"ueben": ueben[it["nr"]]} if it["nr"] in ueben else {})})
    return {"schema": "classroom.test/1", "titel": quelle["titel"], "kompetenzen": kompetenzen}


def _eintragen(stunde, bogen, ziel, name, test, thema, art=None) -> str:
    """Testdatei schreiben und als Übung der Stunde eintragen. Rückgabe: Pfad relativ zum Paket."""
    inhalt = (json.dumps(test, ensure_ascii=False, indent=1) + "\n").encode()
    datei = ziel / "tests" / f"{name}.json"
    datei.parent.mkdir(exist_ok=True)
    datei.write_bytes(inhalt)
    stunde["uebungen"].append({
        "set": f"test-{name}", "titel": test["titel"], "titel_alt": test["titel"],
        "url": f"/{ziel.name}/tests/{name}.json", "pflicht": False,
        "gruppe": bogen.get("titel") or bogen["name"], "sha256": hashlib.sha256(inhalt).hexdigest(),
        **({"thema_alt": str(thema)} if thema else {}), **({"art": art} if art else {})})
    return datei.relative_to(ziel).as_posix()


def ins_paket(root, ziel, manifest) -> list[str]:
    """Tests zu Selbstdiagnosebögen und Kopfübungen ins gebaute Klassenpaket schreiben (in place).

    Bögen werden dabei aus der Quelle erneuert, Tipps und Blattziele des Bestands bleiben. Ohne lesbare
    Quelle bleibt der Eintrag unverändert. Rückgabe: geschriebene Pfade relativ zum Paket."""
    root, ziel = Path(root), Path(ziel)
    geschrieben = []
    for stunde in manifest["stunden"]:
        for bogen in stunde["material"]:
            quelle = root / (stunde.get("einheit") or "") / bogen["name"]
            if bogen.get("kind") == "loesung" or not stunde.get("einheit") or not quelle.is_file():
                continue
            items = []
            if bogen.get("diagnose"):
                items = eintraege(quelle.read_text(encoding="utf-8"))
                if not items:
                    continue
                bestand = {str(it["nr"]): it for it in bogen["diagnose"]}
                for it in items:
                    it.update({k: v for k, v in bestand.get(it["nr"], {}).items() if k in ("tipp", "ziel")})
                bogen["diagnose"] = items
            name = test_name(stunde["einheit"], bogen["name"])
            kennung = f"test-{name}"
            if any(u["set"] == kennung for u in stunde.get("uebungen") or []):
                stunde["uebungen"] = [u for u in stunde["uebungen"] if u["set"] != kennung]
            aufgaben = quelle.with_suffix(".test.yaml")
            if not aufgaben.is_file():
                continue
            daten = YAML(typ="safe").load(aufgaben.read_text(encoding="utf-8"))
            if items:
                test = kompetenztest(daten, items, aufgaben.name)
            elif kopfuebung.ist_kopfuebung(daten):
                test = kopfuebung.kompetenztest(daten, aufgaben.name)
            else:
                raise ValueError(f"{aufgaben.name}: `titel` und `aufgaben` erwartet.")
            if not stunde.get("uebungen"):
                stunde["uebungen"] = []
            geschrieben.append(_eintragen(stunde, bogen, ziel, name, test, daten.get("thema"),
                                          None if items else "Kopfübung"))
            for it in items:
                it["test"] = kennung
    return geschrieben
