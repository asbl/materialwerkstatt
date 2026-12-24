"""Kopfübungen als Kompetenztest: Aufgaben aus `<blatt>.test.yaml` neben dem Arbeitsblatt.

Jede Aufgabe wird eine eigene Kompetenz. So zeigt Classroom eine Aufgabe nach der anderen und wertet sie
einzeln aus. Die `id` benennt die Fertigkeit und bleibt auf allen Blättern gleich. Beschreibung und Beispiel:
docs/digitale-uebungen.md. Varianten und Aufgabenformat prüft der Server beim Paketcheck.
"""

from __future__ import annotations

import re

KENNUNG = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")


def _ueben(wert, ort: str) -> dict:
    """Übungslink `{app, modus, stufe}`; Classroom löst ihn mit seinem App-Katalog auf."""
    if (not isinstance(wert, dict) or wert.keys() != {"app", "modus", "stufe"}
            or not all(isinstance(wert[k], str) and wert[k] for k in ("app", "modus"))
            or type(wert["stufe"]) is not int):
        raise ValueError(f"{ort}: `ueben` braucht app, modus und stufe.")
    return dict(wert)


def ist_kopfuebung(quelle) -> bool:
    return isinstance(quelle, dict) and "aufgaben" in quelle


def kompetenztest(quelle: dict, datei: str) -> dict:
    """Testdatei `classroom.test/1` aus `titel` und `aufgaben`."""
    unbekannt = quelle.keys() - {"titel", "thema", "aufgaben"}
    if unbekannt:
        raise ValueError(f"{datei}: Unbekannte Angaben: {', '.join(sorted(map(str, unbekannt)))}")
    aufgaben = quelle.get("aufgaben")
    if not isinstance(quelle.get("titel"), str) or not isinstance(aufgaben, list) or not aufgaben:
        raise ValueError(f"{datei}: `titel` und `aufgaben` erwartet.")
    kompetenzen, gesehen = [], set()
    for nummer, eintrag in enumerate(aufgaben, 1):
        ort = f"{datei}, Aufgabe {nummer}"
        if not isinstance(eintrag, dict):
            raise ValueError(f"{ort}: Objekt erwartet.")
        aufgabe = dict(eintrag)
        kennung, titel = aufgabe.pop("id", None), aufgabe.pop("titel", None)
        if not isinstance(kennung, str) or not KENNUNG.fullmatch(kennung):
            raise ValueError(f"{ort}: `id` aus höchstens 32 Kleinbuchstaben, Ziffern und Bindestrichen erwartet.")
        if kennung in gesehen:
            raise ValueError(f"{ort}: `id` {kennung} ist doppelt.")
        gesehen.add(kennung)
        if not isinstance(titel, str) or not titel.strip():
            raise ValueError(f"{ort}: `titel` fehlt.")
        ueben = {"ueben": _ueben(aufgabe.pop("ueben"), ort)} if "ueben" in aufgabe else {}
        kompetenzen.append({"id": kennung, "titel": titel, **ueben, "aufgaben": [aufgabe]})
    return {"schema": "classroom.test/1", "titel": quelle["titel"], "kompetenzen": kompetenzen}
