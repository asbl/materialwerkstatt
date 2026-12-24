"""Digitale Übungen: Lernapps an Arbeitsblätter hängen — reine Funktionen.

Eine Übung wird dort angegeben, wo sie fachlich hingehört: im Frontmatter des Arbeitsblatts.

    uebungen:
      - app: c8_punktefeld        # App-Ordner (oder die Kennung, z. B. c8), siehe app_dirs()
        modus: zerlegen           # Modus aus dem App-Manifest
        stufe: 1                  # Stufe, die dieser Modus kennt
        pflicht: true             # optional; Standard: freiwillig
        titel: Punktefeld         # optional; Standard: Modus und Stufe aus dem Manifest
        titel_alt: Zerlegen üben  # optionaler Titel für die fachliche Ansicht
        thema_alt: Multiplikation # optionales Thema statt des App-Themas
        profil: F                 # optional: F, S oder Fuchs (Standard: das leichteste Profil, das der Modus anbietet)
        runde: 8                  # optional: Aufgaben je Runde (3–30)
      - c8_punktefeld/ergaenzen/1 # Kurzform app/modus/stufe

Ältere Einheiten mit `online_uebungen.yaml` (Plan, Abschnitt 7) werden in dasselbe Format übersetzt.
Geprüft wird gegen die Manifeste der Apps; eine ungültige Angabe wird nie still korrigiert,
sondern als Fehler gemeldet und nicht veröffentlicht.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from urllib.parse import urlencode

from ruamel.yaml import YAML

PROFILE = {"f": "F", "s": "S", "standard": "S", "fuchs": "Fuchs"}
PROFIL_FOLGE = ("F", "S", "Fuchs")      # vom leichtesten zum schwersten
SET_FILE = "online_uebungen.yaml"
SLUG = re.compile(r"[^a-z0-9]+")
ENV = "MATERIAL_LERNAPPS_DIR"
INFORMATIK_ENV = "MATERIAL_INFORMATIK_LERNAPPS_DIR"


def lernapps_dir(env=None) -> Path | None:
    """Ermittelt den Container über MATERIAL_LERNAPPS_DIR — ohne Blick auf Nachbarordner."""
    env = os.environ if env is None else env
    value = env.get(ENV)
    if not value:
        return None
    path = Path(value).expanduser()
    return path if _hat_apps(path) else None


def _hat_apps(path: Path) -> bool:
    return any(manifest.is_file() for folder in app_dirs(path) for manifest in folder.glob("*/manifest.json"))


def lernapps_dirs(env=None) -> tuple[Path, ...]:
    """Mathe und Informatik aus ihren Umgebungsvariablen laden, ohne Nachbarordner."""
    env = os.environ if env is None else env
    informatik = None
    value = env.get(INFORMATIK_ENV)
    if value:
        path = Path(value).expanduser()
        informatik = path if _hat_apps(path) else None
    return tuple(dict.fromkeys(path.resolve() for path in (lernapps_dir(env), informatik) if path is not None))


def _sammlung(base: Path) -> dict:
    try:
        return json.loads((base / "sammlung.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def app_dirs(base: Path) -> list[Path]:
    """Ordner mit App-Ordnern: in der App-Sammlung (sammlung.json) <apps_pfad>/<bereich>/apps je Bereich
    (apps_pfad = apps-Submodul des Containers, sonst „."), sonst apps/.
    Die fertigen Dateien liegen in beiden Fällen in base/dist/."""
    s = _sammlung(base)
    bereiche = s.get("bereiche")
    prefix = s.get("apps_pfad", ".")
    dirs = [base / prefix / b / "apps" for b in bereiche] if bereiche else [base / "apps"]
    return [d for d in dirs if d.is_dir()]


def kern_dir(base: Path) -> Path:
    """Ordner core/ der Lernapps (in der App-Sammlung: die Engine mit eigener Adresse, sonst die erste)."""
    engines = _sammlung(base).get("engines") or {}
    if engines:
        eng = next((e for e in engines.values() if e.get("web")), next(iter(engines.values())))
        return base / eng["pfad"] / "core"
    return base / "core"


def _profile(mode) -> list[str]:
    """Lernprofile, in denen die App den Modus zeigt (wie engine.modesFor der Lernapps): `profiles` schränkt ein,
    Übungen mit Zeit gibt es im F-Profil nicht. Ohne Angabe (z. B. Informatik) sind alle möglich."""
    erlaubt = mode.get("profiles") or PROFIL_FOLGE
    return [p for p in PROFIL_FOLGE if p in erlaubt and not (p == "F" and mode.get("timed"))]


def load_katalog(base: Path | None) -> dict:
    """App-Ordner -> {name, id, datei, titel, modi: {id: {titel, stufen, profile}}, stufen: {id: titel}, gebaut}."""
    out = {}
    if base is None:
        return out
    om_apps = os.environ.get('OM_MATHE_APPS')
    quellen = Path(om_apps).expanduser() if om_apps else None
    for manifest_path in [m for d in app_dirs(base) for m in sorted(d.glob("*/manifest.json"))]:
        try:
            m = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        name = manifest_path.parent.name
        if base.name == 'mathe-apps-container' and quellen is not None:
            quelle = quellen / manifest_path.parents[2].name / 'apps' / name / 'manifest.json'
            if quelle.is_file():
                fach = json.loads(quelle.read_text(encoding='utf-8'))
                if (fach.get('id'), fach.get('file')) != (m.get('id'), m.get('file')):
                    raise ValueError(f'Abweichende App-Kennung in {quelle}')
                m.update({key: fach[key] for key in ('title', 'topic', 'subject', 'topic_id', 'subtopic') if key in fach})
        if name in out:
            continue      # erster Bereich gewinnt (der Build bricht bei doppelten Namen ohnehin ab)
        stufen = {lv["id"]: str(lv.get("title", lv["id"])) for lv in m.get("levels", []) if isinstance(lv, dict) and "id" in lv}
        modi = {}
        for mode in m.get("modes", []):
            if not isinstance(mode, dict) or "id" not in mode or mode.get("free"):
                continue      # freie Spiele haben keine Runde und melden nichts
            modi[mode["id"]] = {"titel": str(mode.get("title", mode["id"])), "stufen": list(mode.get("levels") or stufen),
                                "profile": _profile(mode)}
        datei = str(m.get("file") or name + ".html")
        dateipfad = base / "dist" / datei
        out[name] = {"name": name, "id": m.get("id"), "datei": datei, "titel": str(m.get("title", name)),
                     **{key: m[key] for key in ("subject", "topic_id", "subtopic") if m.get(key)},
                     "thema": str(m.get("topic") or "").strip(),
                     "modi": modi, "stufen": stufen, "gebaut": dateipfad.is_file(), "dateipfad": str(dateipfad)}
    return out


def _app(katalog, value):
    """App über den Ordnernamen (c8_punktefeld) oder die Kennung (c8) finden."""
    value = str(value or "").strip()
    if value in katalog:
        return katalog[value]
    return next((a for a in katalog.values() if a["id"] == value), None)


def _slug(*parts) -> str:
    return SLUG.sub("-", "-".join(str(p) for p in parts if p not in (None, "")).lower()).strip("-")


def normalize(spec, katalog, quelle, prefix=""):
    """Eine Übungsangabe prüfen. Rückgabe (set, None) oder (None, Fehlertext)."""
    if isinstance(spec, str):
        teile = [t.strip() for t in spec.split("/")]
        if len(teile) != 3:
            return None, f"{quelle}: Kurzform heißt app/modus/stufe, nicht {spec!r}"
        spec = {"app": teile[0], "modus": teile[1], "stufe": teile[2]}
    if not isinstance(spec, dict):
        return None, f"{quelle}: Übung muss eine Angabe mit app, modus und stufe sein"
    app = _app(katalog, spec.get("app"))
    if app is None:
        return None, f"{quelle}: App {spec.get('app')!r} gibt es nicht in den Lernapps"
    modus = str(spec.get("modus") or "").strip()
    if modus not in app["modi"]:
        return None, f"{quelle}: {app['name']} kennt den Modus {modus!r} nicht (möglich: {', '.join(app['modi'])})"
    try:
        stufe = int(spec.get("stufe"))
    except (TypeError, ValueError):
        return None, f"{quelle}: Stufe fehlt oder ist keine Zahl"
    if stufe not in app["modi"][modus]["stufen"]:
        moeglich = ", ".join(str(s) for s in app["modi"][modus]["stufen"])
        return None, f"{quelle}: {app['name']}/{modus} hat keine Stufe {stufe} (möglich: {moeglich})"
    profil = None
    if spec.get("profil") not in (None, ""):
        profil = PROFILE.get(str(spec["profil"]).strip().lower())
        if profil is None:
            return None, f"{quelle}: Profil {spec['profil']!r} unbekannt (F, S oder Fuchs)"
    # In einem unpassenden Profil blendet die App den Modus aus, der Link führte also nicht zur Übung.
    profile = app["modi"][modus]["profile"]
    if not profile:
        return None, f"{quelle}: {app['name']}/{modus} ist in keinem Lernprofil verfügbar"
    if profil is None:
        profil = profile[0]
    elif profil not in profile:
        return None, f"{quelle}: {app['name']}/{modus} gibt es nicht im Profil {profil} (möglich: {', '.join(profile)})"
    runde = spec.get("runde")
    if runde not in (None, ""):
        if not (isinstance(runde, int) and 3 <= runde <= 30):
            return None, f"{quelle}: runde muss eine Zahl von 3 bis 30 sein"
    else:
        runde = None
    if not app["gebaut"]:
        return None, f"{quelle}: {app['datei']} ist noch nicht gebaut (im Container: python3 tools/sammlung.py bauen {app['name']})"
    variante = f"{app['modi'][modus]['titel']} – {app['stufen'].get(stufe, 'Stufe ' + str(stufe))}"
    titel = str(spec.get("titel") or "").strip() or variante
    katalogdaten = {"app_titel": f"{app['titel']} · {variante}"}
    katalogdaten.update({key: app[key] for key in ("subject", "topic_id", "subtopic") if app.get(key)})
    if app.get("thema"):
        katalogdaten["app_thema"] = app["thema"]
    for feld in ("titel_alt", "thema_alt"):
        wert = spec.get(feld)
        if wert is not None and not isinstance(wert, str):
            return None, f"{quelle}: {feld} muss Text sein"
        if wert and wert.strip():
            katalogdaten[feld] = wert.strip()
    return {
        **katalogdaten,
        "id": str(spec.get("id") or "").strip() or _slug(prefix, app["name"], modus, stufe),
        "titel": titel, "app": app["name"], "datei": app["datei"], "modus": modus, "stufe": stufe,
        "profil": profil, "runde": runde, "pflicht": spec.get("pflicht") is True, "dateipfad": app["dateipfad"],
    }, None


def aus_frontmatter(metadata, katalog, quelle, prefix=""):
    """`uebungen:` aus dem Frontmatter eines Arbeitsblatts -> (sets, fehler)."""
    raw = (metadata or {}).get("uebungen")
    if raw in (None, "", []):
        return [], []
    if not isinstance(raw, list):
        raw = [raw]
    sets, fehler = [], []
    for spec in raw:
        s, err = normalize(spec, katalog, quelle, prefix)
        if err:
            fehler.append(err)
        else:
            sets.append(s)
    return sets, fehler


def aus_einheit(folder, katalog, pflicht=()):
    """`online_uebungen.yaml` einer Einheit (Format aus dem Klasse-5-Plan) -> (sets, fehler)."""
    path = Path(folder) / SET_FILE
    if not path.is_file():
        return [], []
    try:
        data = YAML(typ="safe").load(path.read_text(encoding="utf-8")) or {}
    except Exception as error:  # noqa: BLE001 - kaputte Datei ist ein Fehler, kein Abbruch
        return [], [f"{SET_FILE}: nicht lesbar ({error})"]
    sets, fehler = [], []
    for item in data.get("sets") or []:
        if not isinstance(item, dict):
            continue
        vorgabe = item.get("vorgabe") if isinstance(item.get("vorgabe"), dict) else {}
        modi = vorgabe.get("modi") or []
        spec = {"id": item.get("id"), "titel": item.get("titel"), "app": item.get("app"),
                "titel_alt": item.get("titel_alt"), "thema_alt": item.get("thema_alt"),
                "modus": modi[0] if len(modi) == 1 else None, "stufe": vorgabe.get("stufe"),
                "profil": vorgabe.get("profil"), "runde": vorgabe.get("runde"), "pflicht": item.get("id") in set(pflicht)}
        s, err = normalize(spec, katalog, f"{SET_FILE}: {item.get('id')}")
        if err:
            fehler.append(err)
        else:
            sets.append(s)
    return sets, fehler


def url(s, klasse, datum):
    """Adresse auf dem Server. Die App liegt im Klassenordner, Modus und Stufe sind fest (lock),
    ohne Profilwahl (embed). Standard ist der Anfängermodus: Profil F (kleine Schritte, kurze Runden;
    bei Modi ohne F das leichteste mögliche, siehe normalize),
    ein vorgerechnetes Beispiel vor der ersten Aufgabe (beispiel=1) und keine automatische
    Sprachausgabe im Klassenzimmer (leise=1); `profil:` im Frontmatter überschreibt das Profil.
    set/stunde ordnen die Meldungen im Dashboard zu. Der Code kommt nie hier hinein."""
    params = {"modus": s["modus"], "stufe": s["stufe"], "profil": s.get("profil") or "F"}
    if s.get("runde"):
        params["runde"] = s["runde"]
    params.update({"lock": 1, "embed": 1, "beispiel": 1, "leise": 1, "set": s["id"], "stunde": datum})
    return f"/{klasse}/apps/{s['datei']}?{urlencode(params)}"
