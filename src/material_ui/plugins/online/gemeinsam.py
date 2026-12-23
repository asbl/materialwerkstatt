"""Übungssets für Material und Classroom gemeinsam prüfen und veröffentlichen."""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

from ruamel.yaml import YAML

from material_core.dotenv import load_dotenv_file
from material_core.metadata import is_material_draft, read_metadata
from material_core.publication_assets import needs_neutral, public_pdf
from material_ui.assets import parse_tags
from material_ui.units import is_exam_name, is_solution_file
from material_ui.plugins.online import delivery, diagnose, publication
from material_ui.plugins.uebungen import katalog


def einsatz_waehlen(daten, datum=None, lerngruppe=None):
    auswahl = [e for e in daten.get("einsatz", [])
               if (not datum or str(e["datum"]) == datum)
               and (not lerngruppe or e.get("lerngruppe") == lerngruppe)]
    termine = {str(e["datum"]) for e in auswahl}
    if not termine:
        raise ValueError("Kein passender Einsatz für Datum und Lerngruppe")
    if len(termine) != 1:
        raise ValueError("Einsatz mit --datum auswählen: " + ", ".join(sorted(termine)))
    tag = termine.pop()
    if date.fromisoformat(tag) > date.today():
        raise ValueError("Einsatz liegt in der Zukunft")
    return tag, {e.get("material") for e in auswahl}


def freigabe_pruefen(quelle, meta, *, loesung=False):
    tags = parse_tags(meta.get("tags"))
    klausur = any(is_exam_name(name) for name in (quelle.stem, meta.get("kind") or "", *tags))
    if (meta.get("online") is not True or not publication.lizenz_frei(meta.get("lizenz"))
            or is_material_draft(quelle) or publication.ist_notiz(quelle.stem, meta.get("title"), meta.get("kind"))
            or (klausur and not publication.online_klausur_freigabe(meta))
            or (not loesung and (meta.get("kind") == "Lösung" or "Lösung" in tags or is_solution_file(quelle)))):
        raise ValueError(f"Freigabe erneut prüfen: {quelle.name}")


def material_aktualisieren(ziel, ordner=None, *, datum=None, lerngruppe=None):
    """Aktualisiert ausgewählte Blätter oder den freigegebenen Klassenbestand."""
    root = Path.cwd()
    datei = ziel / "manifest.json"
    manifest = json.loads(datei.read_text())
    ausgewaehlt = set()
    if ordner:
        daten = YAML(typ="safe").load((ordner / "einheit.yaml").read_text())
        datum, verwendet = einsatz_waehlen(daten, datum, lerngruppe)
        stunde, = [s for s in manifest["stunden"] if s["einheit"] == ordner.relative_to(root).as_posix()
                   and s["datum"] == datum]
        for name in YAML(typ="safe").load((ordner / katalog.SET_FILE).read_text()).get("arbeitsblaetter", []):
            if (Path(name).name != name or not name.startswith("ab_") or not name.endswith(".qmd")
                    or is_material_draft(name)
                    or not any(e.get("material") == name for e in daten["einsatz"])):
                raise ValueError(f"Kein fertiges, eingesetztes Arbeitsblatt: {name}")
            if name not in verwendet:
                continue
            if name in daten.get("nicht_verwendet", []) or not daten.get("arbeitsblaetter_fertig", {}).get(name):
                raise ValueError(f"Arbeitsblatt noch nicht fertig: {name}")
            ausgewaehlt.add((stunde["einheit"], name))
            meta = read_metadata((ordner / name).read_text())
            freigabe_pruefen(ordner / name, meta)
            if not any(m["name"] == name for m in stunde["material"]):
                pdf = "material/" + stunde["einheit"].replace("/", "__") + "/" + Path(name).with_suffix(".pdf").name
                stunde["material"].append(dict(name=name, titel=meta["title"], pdf=pdf, kind="worksheet",
                    lizenz=meta["lizenz"], fertig=True, online=True, rolle="unterricht"))
    erneuert = {}
    for stunde in manifest["stunden"]:
        for m in stunde["material"]:
            if ordner and (stunde["einheit"], m["name"]) not in ausgewaehlt:
                continue
            quelle = (root / stunde["einheit"] / m["name"]).resolve()
            if not quelle.is_relative_to(root / "unterricht") or not quelle.is_file():
                raise ValueError(f"Quelle nicht gefunden: {quelle.name}")
            if not publication.lizenz_frei(m.get("lizenz")):
                continue  # gesondert bereinigte Fremdmaterialien niemals durch Originale ersetzen
            dst = (ziel / m["pdf"]).resolve()
            if not dst.is_relative_to(ziel / "material"):
                raise ValueError("Materialziel außerhalb des Pakets")
            text = quelle.read_text()
            meta = read_metadata(text)
            freigabe_pruefen(quelle, meta, loesung=m.get("kind") == "loesung")
            privat = needs_neutral(root, text)
            if dst not in erneuert:
                original = root / "build/pdf" / quelle.relative_to(root).with_suffix(".pdf")
                if not privat:
                    from material_core.builds import BuildService
                    service = BuildService(root, None)
                    if service.pdf_is_current(quelle) is not True:
                        raise ValueError(f"Bitte zuerst bauen: {quelle.name}")
                    original = service.find_pdf(quelle)
                pdf = public_pdf(root, quelle, original)
                dst.parent.mkdir(parents=True, exist_ok=True)
                publication.pdf_ohne_autor(pdf, dst)
                erneuert[dst] = publication.file_hash(dst)
                if m.get("kind") != "loesung" and not publication.vorschaubild(dst, dst.with_suffix(".jpg")):
                    raise ValueError(f"Vorschau fehlt: {quelle.name}")
            m["sha256"] = erneuert[dst]
            if m.get("kind") != "loesung":
                m["thumb"] = dst.with_suffix(".jpg").relative_to(ziel).as_posix()
    diagnose.ins_paket(root, ziel, manifest)
    paket_hashes(ziel, manifest)
    datei.write_text(json.dumps(manifest, ensure_ascii=False))
    print(ziel.name, len(erneuert), "öffentliche PDFs aufbereitet", flush=True)


def paket_hashes(ziel, manifest):
    """Ergänzt fehlende Prüfsummen alter Pakete, ohne beschädigte PDFs zu übernehmen."""
    hashes = {}
    for stunde in manifest["stunden"]:
        for m in stunde["material"]:
            pdf = (ziel / m["pdf"]).resolve()
            if not pdf.is_relative_to(ziel.resolve() / "material") or not pdf.is_file():
                raise ValueError(f"PDF fehlt im Paket: {m['pdf']}")
            if pdf not in hashes:
                hashes[pdf] = publication.file_hash(pdf)
            if m.get("sha256") and m["sha256"] != hashes[pdf]:
                raise ValueError(f"Abweichende PDF im Basispaket: {m['pdf']}")
            m["sha256"] = hashes[pdf]
        for u in stunde.get("uebungen", []):
            app = u.get("app")
            if not app:
                continue
            if Path(app).name != app or not (ziel / "apps" / app).is_file():
                raise ValueError(f"App fehlt im Paket: {app}")
            if app not in hashes:
                hashes[app] = publication.file_hash(ziel / "apps" / app)
            u["sha256"] = hashes[app]


def server_umgebung(server):
    # Die getrennten Pakete können neben online-material ausgecheckt sein.
    env = os.environ.copy()
    quellen = [server.parent / name / "src" for name in ("classroom_core", "classroom_frontend")]
    if all(p.is_dir() for p in quellen):
        env["PYTHONPATH"] = os.pathsep.join(map(str, quellen))
    return env


def paket_pruefen(ziel, server):
    paket = ziel.with_suffix(".zip")
    paket.write_bytes(publication.make_package(ziel))
    subprocess.run([server / ".venv/bin/python", "-m", "invoke", "paketcheck", "--klasse", ziel.name,
                    "--paket", paket], cwd=server, env=server_umgebung(server), check=True)


def bestand(klasse, tmp, server):
    if not re.fullmatch(r"klasse-[0-9]{2}", klasse):
        raise ValueError("Ungültige Klasse")
    basis = server / "build/online" / (klasse + ".zip")
    target = delivery.target_for(klasse)
    if target[0] != "https" or not target[1].startswith("https://"):
        raise ValueError("HTTPS-Veröffentlichungsziel erforderlich")
    live, revision = delivery.published_manifest(target, klasse)
    with zipfile.ZipFile(basis) as z:
        if json.loads(z.read(klasse + "/manifest.json")) != live or any(
                not n.startswith(klasse + "/") or ".." in Path(n).parts for n in z.namelist()):
            raise ValueError("Klassenbestand nicht aktuell oder ungültig")
        z.extractall(tmp)
    ziel = tmp / klasse
    material_aktualisieren(ziel)
    paket_pruefen(ziel, server)
    return ziel, target, revision, basis


def vorbereiten(ordner, tmp, server, container, quellen, datum=None, lerngruppe=None):
    einheit = ordner.relative_to(Path.cwd()).as_posix()
    klasse = next(p for p in ordner.parts if p.startswith('klasse-') and p[7:].isdigit())
    daten = YAML(typ='safe').load((ordner / 'einheit.yaml').read_text())
    datum, _ = einsatz_waehlen(daten, datum, lerngruppe)
    ziel = tmp / klasse
    basis = server / 'build/online' / (klasse + '.zip')
    target = delivery.target_for(klasse)
    if target[0] != 'https' or not target[1].startswith('https://'):
        raise ValueError('HTTPS-Veröffentlichungsziel erforderlich')
    live, revision = delivery.published_manifest(target, klasse)
    (tmp / 'live.json').write_text(json.dumps(live))
    (tmp / 'apps').symlink_to(quellen / 'sek/apps')
    apps = tmp / 'dist'
    specs = YAML(typ='safe').load((ordner / katalog.SET_FILE).read_text())['sets']
    namen = sorted({s['app'] for s in specs})
    verfuegbar = katalog.load_katalog(tmp)
    if not namen or any(name not in verfuegbar for name in namen):
        raise ValueError('Unbekannte oder leere App-Auswahl')
    subprocess.run([sys.executable, container / 'engines/sek/build.py', '--apps', tmp / 'apps', '--apps', quellen / 'grundschule/apps',
                    '--dist', apps, '--web', json.loads((container / 'sammlung.json').read_text())['engines']['sek']['web'],
                    *namen], check=True)
    sets, fehler = katalog.aus_einheit(ordner, katalog.load_katalog(tmp))
    if fehler or len({s['id'] for s in sets}) != len(specs) or not all(s.get('titel_alt') and s.get('thema_alt') for s in sets):
        raise ValueError(f'Fehlerhafte Sets, doppelte IDs oder fehlende Classroom-Titel: {fehler}')
    kandidat = dict(einheit=einheit, datum=datum, titel=daten['titel'], thema=daten['thema'],
                     lerngruppe='', materials=[])
    neu = publication.build_manifest(klasse, [kandidat], {}, {einheit: sets}, {},
            datetime.now(timezone.utc).isoformat(), url_for=lambda s, d: katalog.url(s, klasse, d))
    datei = tmp / 'neu.json'
    datei.write_text(json.dumps(neu))
    python = server / '.venv/bin/python'
    subprocess.run([python, '-m', 'data.unterrichtspaket', ziel, basis, datei, apps], cwd=server, env=server_umgebung(server), check=True)
    material_aktualisieren(ziel, ordner, datum=datum, lerngruppe=lerngruppe)
    paket_pruefen(ziel, server)
    print(klasse, len(sets), 'Sets geprüft', flush=True)
    return ziel, target, revision, basis


def senden(ziel, target, revision, basis):
    klasse = ziel.name
    if delivery.published_manifest(target, klasse)[1] != revision:
        raise ValueError('Online-Stand hat sich geändert')
    delivery.upload(ziel, target, False, revision)
    live = pruefen(ziel, target)
    (ziel / 'manifest.json').write_text(json.dumps(live, ensure_ascii=False))
    archiv = basis.with_suffix('.neu.zip')
    archiv.write_bytes(publication.make_package(ziel))
    shutil.copyfile(basis, basis.with_suffix('.vorher.zip'))
    archiv.replace(basis)


def pruefen(ziel, target):
    """Prüft den Classroom-Release über die authentifizierte Schema-1-Projektion."""
    live, _ = delivery.published_manifest(target, ziel.name)
    lokal = json.loads((ziel / "manifest.json").read_text())
    if not live:
        raise ValueError("Kein veröffentlichter Classroom-Stand")
    # Ein Lösungsblatt kann mehreren Arbeitsblättern derselben Stunde zugeordnet sein.
    def beleg(m):
        return m["pdf"], m.get("name"), m.get("zu"), m.get("sha256")

    fehler = []
    if len(live["stunden"]) != len(lokal["stunden"]):
        fehler.append("Anzahl der Stunden weicht ab")
    for st in lokal["stunden"]:
        treffer = [s for s in live["stunden"] if (s.get("einheit"), s["datum"]) ==
                   (st.get("einheit"), st["datum"])]
        if len(treffer) != 1:
            fehler.append(f"Stunde fehlt oder ist mehrdeutig: {st['datum']} {st.get('einheit')}")
            continue
        online = treffer[0]
        if len(online["material"]) != len(st["material"]) or len(online.get("uebungen", [])) != len(st.get("uebungen", [])):
            fehler.append(f"Anzahl der Materialien oder Übungen weicht ab: {st['datum']}")
        erwartet = Counter(map(beleg, st["material"]))
        vorhanden = Counter(map(beleg, online["material"]))
        abweichend = (erwartet - vorhanden) + (vorhanden - erwartet)
        for pdf in sorted({key[0] for key in abweichend}):
            fehler.append(f"PDF fehlt oder weicht ab: {pdf}")
        for m in st["material"]:
            pdf = m["pdf"]
            datei = (ziel / pdf).resolve()
            if (not datei.is_relative_to(ziel.resolve() / "material") or not datei.is_file()
                    or publication.file_hash(datei) != m.get("sha256")):
                fehler.append(f"PDF fehlt oder weicht im Paket ab: {pdf}")
        for u in st.get("uebungen", []):
            sets = [v for v in online.get("uebungen", []) if v["set"] == u["set"]]
            if len(sets) != 1 or any(sets[0].get(k) != u.get(k) for k in
                                     ("app", "url", "titel", "titel_alt", "thema_alt", "pflicht")):
                fehler.append(f"Set fehlt oder weicht ab: {u['set']}")
                continue
            app = u.get("app")
            if app:
                if Path(app).name != app or not (ziel / "apps" / app).is_file():
                    fehler.append(f"App fehlt im Paket: {app}")
                elif sets[0].get("v") != publication.file_hash(ziel / "apps" / app)[:16]:
                    fehler.append(f"Abweichende App-Version: {app}")
    if fehler:
        raise ValueError("\n".join(fehler))
    print(ziel.name, "Classroom-Release geprüft", flush=True)
    return live


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ordner', nargs='*', type=Path)
    parser.add_argument('--bestand', action='append', default=[])
    parser.add_argument("--datum", help="Einsatzdatum JJJJ-MM-TT")
    parser.add_argument("--lerngruppe", help="Lokale Auswahl bei mehreren Einsätzen")
    modus = parser.add_mutually_exclusive_group()
    modus.add_argument('--publish', action='store_true')
    modus.add_argument('--verify', action='store_true')
    args = parser.parse_args()
    if not args.ordner and not args.bestand:
        parser.error("Einheitenordner oder --bestand klasse-NN angeben")
    load_dotenv_file(Path(__file__).resolve().parents[4] / '.env', os.environ)
    if args.bestand and (args.datum or args.lerngruppe):
        parser.error("--bestand erlaubt keine Einschränkung auf einzelne Einsätze")
    server = Path(os.environ["OM_SERVER_DIR"]).resolve()
    if args.ordner:
        container = Path(os.environ["MATERIAL_LERNAPPS_DIR"]).resolve()
        quellen = Path(os.environ["OM_MATHE_APPS"]).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        pakete = [vorbereiten(p.resolve(), Path(tempfile.mkdtemp(dir=tmp)), server, container, quellen, args.datum, args.lerngruppe)
                  for p in args.ordner]
        pakete.extend(bestand(k, Path(tempfile.mkdtemp(dir=tmp)), server) for k in args.bestand)
        if len({p[0].name for p in pakete}) != len(pakete):
            parser.error('Pro Klasse nur eine Einheit je Lauf')
        if args.publish:
            for paket in pakete:
                senden(*paket)
        elif args.verify:
            for ziel, target, _, _ in pakete:
                pruefen(ziel, target)


if __name__ == '__main__':
    main()
