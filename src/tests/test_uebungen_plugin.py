"""Tests für das Plugin uebungen: Lernapps-Katalog, Prüfung der Angaben, Adressen auf dem Server."""
import json
from urllib.parse import parse_qs, urlsplit

import pytest

from material_ui.plugins.uebungen import Uebungen, katalog as k


@pytest.fixture
def lernapps(tmp_path):
    app = tmp_path / "apps/c8_punktefeld"
    app.mkdir(parents=True)
    (app / "manifest.json").write_text(json.dumps({
        "id": "c8", "file": "c8_punktefeld.html", "title": "Punktefeld",
        "modes": [{"id": "zerlegen", "title": "Zerlegen", "levels": [1, 2, 3]},
                  {"id": "waehlen", "title": "Zerlegen oder ergänzen?", "levels": [2, 3]},
                  {"id": "spiel", "title": "Spiel", "free": True, "levels": []}],
        "levels": [{"id": 1, "title": "Einer mal Zahl bis 20"}, {"id": 2, "title": "bis 50"}, {"id": 3, "title": "bis 100"}],
    }), encoding="utf-8")
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist/c8_punktefeld.html").write_text("<html></html>", encoding="utf-8")
    return tmp_path


def test_katalog_liest_manifeste_ohne_freie_spiele(lernapps):
    kat = k.load_katalog(lernapps)
    assert list(kat) == ["c8_punktefeld"]
    assert kat["c8_punktefeld"]["gebaut"] is True
    assert list(kat["c8_punktefeld"]["modi"]) == ["zerlegen", "waehlen"]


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
    assert q == {"modus": "zerlegen", "stufe": "1", "lock": "1", "embed": "1", "set": "ab-c8-punktefeld-zerlegen-1", "stunde": "2026-12-09"}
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


def test_lernapps_dir_aus_umgebung(lernapps, tmp_path):
    assert k.lernapps_dir({k.ENV: str(lernapps)}) == lernapps
    assert Uebungen(lernapps).datei({"datei": "c8_punktefeld.html"}) == lernapps / "dist/c8_punktefeld.html"
    assert Uebungen(lernapps).datei({"datei": "fehlt.html"}) is None
