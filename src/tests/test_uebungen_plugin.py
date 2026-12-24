"""Tests für das Plugin uebungen: Lernapps-Katalog, Prüfung der Angaben, Adressen auf dem Server."""
import json
from urllib.parse import parse_qs, parse_qsl, urlsplit

import pytest

from material_ui.plugins.uebungen import Uebungen, katalog as k


@pytest.fixture
def lernapps(tmp_path):
    app = tmp_path / "apps/c8_punktefeld"
    app.mkdir(parents=True)
    (app / "manifest.json").write_text(json.dumps({
        "id": "c8", "file": "c8_punktefeld.html", "title": "Punktefeld", "topic": "Multiplikation",
        "subject": "mathematik", "topic_id": "multiplikation", "subtopic": "punktefeld",
        "modes": [{"id": "zerlegen", "title": "Zerlegen", "levels": [1, 2, 3]},
                  {"id": "waehlen", "title": "Zerlegen oder ergänzen?", "levels": [2, 3]},
                  {"id": "spiel", "title": "Spiel", "free": True, "levels": []}],
        "levels": [{"id": 1, "title": "Einer mal Zahl bis 20"}, {"id": 2, "title": "bis 50"}, {"id": 3, "title": "bis 100"}],
    }), encoding="utf-8")
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist/c8_punktefeld.html").write_text("<html></html>", encoding="utf-8")
    return tmp_path


def test_fachliche_vorgaben_lassen_app_und_blatt_unveraendert(lernapps):
    spec = dict(app="c8", modus="zerlegen", stufe=2, titel="Nr. 1", titel_alt="Zerlegen", thema_alt="Rechnen")
    sets, fehler = k.aus_frontmatter({"uebungen": [spec]}, k.load_katalog(lernapps), "blatt.qmd")
    assert not fehler
    assert sets[0]["app_titel"] == "Punktefeld · Zerlegen – bis 50"
    assert sets[0]["app_thema"] == "Multiplikation"
    assert [sets[0][key] for key in ('subject', 'topic_id', 'subtopic')] == ['mathematik', 'multiplikation', 'punktefeld']
    assert (sets[0]["titel"], sets[0]["titel_alt"], sets[0]["thema_alt"]) == ("Nr. 1", "Zerlegen", "Rechnen")


def test_katalog_liest_manifeste_ohne_freie_spiele(lernapps):
    kat = k.load_katalog(lernapps)
    assert list(kat) == ["c8_punktefeld"]
    assert kat["c8_punktefeld"]["gebaut"] is True
    assert list(kat["c8_punktefeld"]["modi"]) == ["zerlegen", "waehlen"]


def test_durchlauf_laed_nur_bei_bedarf_und_sieht_neue_builds(lernapps, monkeypatch):
    service = Uebungen(lernapps)
    reads = []
    load = k.load_katalog

    def counted(base):
        reads.append(base)
        return load(base)

    monkeypatch.setattr(k, 'load_katalog', counted)
    batch = service.durchlauf()
    assert batch.aus_einheit(lernapps) == ([], [])
    assert batch.aus_frontmatter({}, 'leer.qmd') == ([], [])
    assert reads == []
    exercise = {'uebungen': ['c8/zerlegen/1']}
    for index in range(100):
        assert batch.aus_frontmatter(exercise, f'ab_{index}.qmd')[1] == []
    (lernapps / k.SET_FILE).write_text('sets: []\n')
    assert batch.aus_einheit(lernapps) == ([], [])
    assert reads == [lernapps]
    (lernapps / 'dist/c8_punktefeld.html').unlink()
    assert 'noch nicht gebaut' in service.durchlauf().aus_frontmatter(exercise, 'ab.qmd')[1][0]
    assert reads == [lernapps, lernapps]


def test_frontmatter_lang_und_kurz(lernapps):
    u = Uebungen(lernapps)
    sets, fehler = u.aus_frontmatter({"uebungen": [
        {"app": "c8_punktefeld", "modus": "zerlegen", "stufe": 1, "pflicht": True, "profil": "f", "runde": 6},
        "c8/waehlen/2",
    ]}, "ab.qmd", "selbstdiagnose")
    assert fehler == []
    assert [s["id"] for s in sets] == ["selbstdiagnose-c8-punktefeld-zerlegen-1", "selbstdiagnose-c8-punktefeld-waehlen-2"]
    assert sets[0]["titel"] == "Zerlegen – Einer mal Zahl bis 20"
    assert (sets[0]["pflicht"], sets[0]["profil"], sets[0]["runde"]) == (True, "F", 6)
    assert sets[1]["pflicht"] is False


@pytest.mark.parametrize("spec,teil", [
    ({"app": "gibtsnicht", "modus": "zerlegen", "stufe": 1}, "gibt es nicht"),
    ({"app": "c8_punktefeld", "modus": "teilen", "stufe": 1}, "kennt den Modus"),
    ({"app": "c8_punktefeld", "modus": "waehlen", "stufe": 1}, "keine Stufe 1"),
    ({"app": "c8_punktefeld", "modus": "spiel", "stufe": 1}, "kennt den Modus"),
    ({"app": "c8_punktefeld", "modus": "zerlegen", "stufe": "x"}, "keine Zahl"),
    ({"app": "c8_punktefeld", "modus": "zerlegen", "stufe": 1, "profil": "Profi"}, "Profil"),
    ({"app": "c8_punktefeld", "modus": "zerlegen", "stufe": 1, "runde": 100}, "runde"),
    ("c8_punktefeld/zerlegen", "Kurzform"),
])
def test_ungueltige_angaben_werden_gemeldet_nicht_korrigiert(lernapps, spec, teil):
    sets, fehler = Uebungen(lernapps).aus_frontmatter({"uebungen": [spec]}, "ab.qmd")
    assert sets == [] and len(fehler) == 1 and teil in fehler[0] and fehler[0].startswith("ab.qmd:")


@pytest.mark.parametrize("angaben,standard,gesperrt", [
    ({}, "F", None),
    ({"profiles": ["F", "S"]}, "F", "Fuchs"),
    ({"profiles": ["S", "Fuchs"]}, "S", "F"),
    ({"profiles": ["Fuchs"]}, "Fuchs", "F"),
    ({"timed": True}, "S", "F"),
])
def test_profil_passt_zum_modus(lernapps, angaben, standard, gesperrt):
    """Ein Profil, in dem die App den Modus ausblendet, führte nur zur Übersicht statt zur Übung."""
    manifest = lernapps / "apps/c8_punktefeld/manifest.json"
    daten = json.loads(manifest.read_text(encoding="utf-8"))
    daten["modes"][0].update(angaben)
    manifest.write_text(json.dumps(daten), encoding="utf-8")
    spec = {"app": "c8", "modus": "zerlegen", "stufe": 1}
    sets, fehler = Uebungen(lernapps).aus_frontmatter({"uebungen": [spec]}, "ab.qmd")
    assert fehler == []
    assert dict(parse_qsl(urlsplit(Uebungen.url(sets[0], "klasse-05", "2026-12-09")).query))["profil"] == standard
    if gesperrt:
        sets, fehler = Uebungen(lernapps).aus_frontmatter({"uebungen": [{**spec, "profil": gesperrt}]}, "ab.qmd")
        assert sets == [] and len(fehler) == 1 and f"nicht im Profil {gesperrt} (möglich: " in fehler[0]


def test_nicht_gebaute_app_ist_ein_fehler(lernapps):
    (lernapps / "dist/c8_punktefeld.html").unlink()
    sets, fehler = Uebungen(lernapps).aus_frontmatter({"uebungen": ["c8_punktefeld/zerlegen/1"]}, "ab.qmd")
    assert sets == [] and "noch nicht gebaut" in fehler[0]


def test_url_ohne_code_mit_fester_uebung(lernapps):
    sets, _ = Uebungen(lernapps).aus_frontmatter({"uebungen": ["c8_punktefeld/zerlegen/1"]}, "ab.qmd", "ab")
    url = Uebungen.url(sets[0], "klasse-05", "2026-12-09")
    parts = urlsplit(url)
    assert parts.path == "/klasse-05/apps/c8_punktefeld.html"
    q = {key: v[0] for key, v in parse_qs(parts.query).items()}
    assert q == {"modus": "zerlegen", "stufe": "1", "profil": "F", "lock": "1", "embed": "1", "beispiel": "1", "leise": "1",
                 "set": "ab-c8-punktefeld-zerlegen-1", "stunde": "2026-12-09"}      # Anfängermodus als Standard
    sets[0]["profil"] = "S"
    assert dict(parse_qsl(urlsplit(Uebungen.url(sets[0], "klasse-05", "2026-12-09")).query))["profil"] == "S"
    assert "code" not in url and "#" not in url


def test_alte_online_uebungen_yaml_wird_uebersetzt(lernapps, tmp_path):
    folder = tmp_path / "einheit"
    folder.mkdir()
    (folder / "online_uebungen.yaml").write_text(
        "schema: 1\nsets:\n  - id: pf-1\n    titel: Punktefeld\n    app: c8_punktefeld\n"
        "    vorgabe: {modi: [zerlegen], stufe: 2, profil: S, runde: 10}\n"
        "  - id: kaputt\n    app: c8_punktefeld\n    vorgabe: {modi: [zerlegen, waehlen], stufe: 2}\n", encoding="utf-8")
    sets, fehler = Uebungen(lernapps).aus_einheit(folder, pflicht=["pf-1"])
    assert [(s["id"], s["stufe"], s["runde"], s["pflicht"]) for s in sets] == [("pf-1", 2, 10, True)]
    assert len(fehler) == 1 and "kaputt" in fehler[0]


def test_app_sammlung_liest_alle_bereiche(lernapps):
    """App-Sammlung (sammlung.json): Apps aus allen Bereichen; der erste Bereich gewinnt bei gleichem Namen."""
    (lernapps / "sammlung.json").write_text(json.dumps({
        "bereiche": {"sek": {}, "grundschule": {}},
        "engines": {"grundschule": {"pfad": "engines/grundschule"}, "sek": {"pfad": "engines/sek", "web": "https://x/"}}}), encoding="utf-8")
    (lernapps / "apps").rename(lernapps / "sek")
    (lernapps / "sek").rename(lernapps / "tmp")
    (lernapps / "sek").mkdir()
    (lernapps / "tmp").rename(lernapps / "sek/apps")
    gs = lernapps / "grundschule/apps/b3_rechenstrich"
    gs.mkdir(parents=True)
    (gs / "manifest.json").write_text(json.dumps({"id": "b3", "file": "b3_rechenstrich.html", "title": "Rechenstrich",
        "modes": [{"id": "strahl", "title": "Strahl"}], "levels": [{"id": 1, "title": "bis 100"}]}), encoding="utf-8")
    (lernapps / "grundschule/apps/c8_punktefeld").mkdir()
    (lernapps / "grundschule/apps/c8_punktefeld/manifest.json").write_text(json.dumps({"id": "c8", "title": "Doppelt", "modes": []}), encoding="utf-8")
    kat = k.load_katalog(lernapps)
    assert sorted(kat) == ["b3_rechenstrich", "c8_punktefeld"]
    assert kat["c8_punktefeld"]["titel"] == "Punktefeld" and kat["c8_punktefeld"]["gebaut"] is True
    assert kat["b3_rechenstrich"]["gebaut"] is False
    assert k.kern_dir(lernapps) == lernapps / "engines/sek/core"
    assert k.lernapps_dir({k.ENV: str(lernapps)}) == lernapps


def test_lernapps_dir_ignoriert_nachbarordner(tmp_path, monkeypatch):
    werkzeug = tmp_path / "materialwerkstatt"
    monkeypatch.setattr(k, "__file__", str(werkzeug / "src/material_ui/plugins/uebungen/katalog.py"))
    container = tmp_path / "lernapps" / "mathe-apps-container"
    app = container / "apps/sek/apps/c8_punktefeld"
    app.mkdir(parents=True)
    (container / "sammlung.json").write_text(json.dumps({"apps_pfad": "apps", "bereiche": {"sek": {}}}))
    (app / "manifest.json").write_text('{"id": "c8"}')

    assert k.lernapps_dir({}) is None  # Nachbarordner werden nicht durchsucht
    assert k.lernapps_dir({k.ENV: str(container)}) == container
    assert list(k.load_katalog(container)) == ["c8_punktefeld"]


def test_lernapps_dir_aus_umgebung(lernapps, tmp_path):
    assert k.lernapps_dir({k.ENV: str(lernapps)}) == lernapps
    assert Uebungen(lernapps).datei({"datei": "c8_punktefeld.html"}) == lernapps / "dist/c8_punktefeld.html"
    assert Uebungen(lernapps).datei({"datei": "fehlt.html"}) is None


def test_mathe_und_informatik_uebungen_aus_ihren_sammlungen(lernapps, tmp_path, monkeypatch):
    werkzeug = tmp_path / "materialwerkstatt"
    monkeypatch.setattr(k, "__file__", str(werkzeug / "src/material_ui/plugins/uebungen/katalog.py"))
    informatik = tmp_path / "informatik/informatik-apps"
    app = informatik / "algorithmen/apps/i1_sortieren"
    app.mkdir(parents=True)
    (informatik / "sammlung.json").write_text(json.dumps({"bereiche": {"algorithmen": {}}}))
    (app / "manifest.json").write_text(json.dumps({
        "id": "i1", "file": "i1_sortieren.html", "modes": [{"id": "bubble", "levels": [1]}],
    }))
    datei = informatik / "dist/i1_sortieren.html"
    datei.parent.mkdir()
    datei.touch()
    # Eine lose Altdatei im ersten Container darf nicht als Informatik-App ausgeliefert werden.
    (lernapps / "dist/i1_sortieren.html").touch()
    sammlungen = k.lernapps_dirs({k.ENV: str(lernapps), k.INFORMATIK_ENV: str(informatik)})
    assert sammlungen == (lernapps, informatik)
    assert k.lernapps_dirs({k.ENV: str(informatik), k.INFORMATIK_ENV: str(informatik)}) == (informatik,)
    uebungen = Uebungen(*sammlungen)
    sets, fehler = uebungen.aus_frontmatter({"uebungen": ["c8/zerlegen/1", "i1/bubble/1"]}, "ab.qmd")
    assert not fehler
    assert [uebungen.datei(s) for s in sets] == [lernapps / "dist/c8_punktefeld.html", datei]


# --- QR-Codes für Arbeitsblätter ---------------------------------------------

def test_qr_svg_und_groessen():
    from material_ui.plugins.uebungen import qr
    assert len(qr.encode("A")) == 21                                   # Version 1
    assert len(qr.encode("https://example.org/?uebung=Nr.+12")) == 29  # Version 3 bei M
    text = qr.svg("Nr. 5")
    assert text.startswith('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 29 29"') and "<path" in text


def test_qr_gleich_der_lernapps_fassung():
    """Modul für Modul wie core/qr.js aus mathe-lernapps (nur wenn node und das Repo da sind)."""
    import shutil
    import subprocess
    from material_ui.plugins.uebungen import katalog as kat, qr
    base = kat.lernapps_dir()
    qr_js = kat.kern_dir(base) / "qr.js" if base is not None else None
    if shutil.which("node") is None or qr_js is None or not qr_js.is_file():
        pytest.skip("node oder mathe-lernapps fehlt")
    texts = [["https://example.org/?uebung=Nr.+5", "M"], ["Zahlen ÄÖÜ ß " * 12, "L"], ["x" * 300, "H"]]
    script = ("global.TextEncoder=require('util').TextEncoder;require(process.argv[1]);"
              "const t=JSON.parse(process.argv[2]);console.log(JSON.stringify(t.map(([s,e])=>{const q=LA.qr.encode(s,e);"
              "return Array.from({length:q.size},(_,y)=>Array.from({length:q.size},(_,x)=>q.dark(x,y)?1:0).join(''))})))")
    out = subprocess.run(["node", "-e", script, str(qr_js), json.dumps(texts)], capture_output=True, text=True, check=True)
    for (text, ecl), js in zip(texts, json.loads(out.stdout)):
        assert ["".join("1" if c else "0" for c in row) for row in qr.encode(text, ecl)] == js


def test_qr_kommandozeile(tmp_path):
    from material_ui.plugins.uebungen import qr
    target = tmp_path / "assets/qr/nr-5.svg"
    assert qr.main(["https://example.org/?uebung=Nr.+5", str(target)]) == 0
    assert target.read_text(encoding="utf-8").startswith("<svg")
    assert qr.main([]) == 2
