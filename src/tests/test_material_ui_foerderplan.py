import base64
import shutil
from pathlib import Path

import pytest
from ruamel.yaml import YAML

from material_ui.app import create_app
from material_ui.config import AppConfig

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
BEREIT = shutil.which("pandoc") is not None and shutil.which("typst") is not None


@pytest.fixture
def client(tmp_path):
    unit = tmp_path / "unterricht/mathematik/klasse-05/rechenbausteine-hybrid"
    unit.mkdir(parents=True)
    (unit / "einheit.yaml").write_text("titel: Rechenbausteine hybrid\n", encoding="utf-8")
    (unit / "a-stellentafel-selbstdiagnose.qmd").write_text(
        '---\ntitle: "Baustein A: Stellentafel – Selbstdiagnose"\n---\n', encoding="utf-8")
    (unit / "a-stellentafel-foerderung.qmd").write_text(
        '---\ntitle: "Förderung A: Stellentafel"\n---\n\n## 1 Nullen als Platzhalter\n\n## 2 Zahlen vergleichen\n',
        encoding="utf-8")
    (unit / "a-stellentafel-selbstdiagnose.test.yaml").write_text(
        "ueben:\n  1: {app: a8_stellenwert, modus: buendeln, stufe: 4}\n", encoding="utf-8")
    assets = tmp_path / "foerderempfehlungen/foerderplaene/assets"
    assets.mkdir(parents=True)
    (assets / "cws-logo.png").write_bytes(PNG)
    app = create_app(config=AppConfig(tmp_path))
    app.testing = True
    try:
        with app.test_client() as test_client:
            yield test_client, tmp_path
    finally:
        app.extensions["material_runtime"].close()


def daten():
    return {
        "schema": 1, "name": "Testkind Muster", "klasse": "5a", "schuljahr": "2026/27",
        "lehrkraft": "Test Lehrkraft", "fach": "Mathematik", "datum": "2026-12-28",
        "einheit": "unterricht/mathematik/klasse-05/rechenbausteine-hybrid",
        "diagnose": {"a": [2, 1]},
    }


def test_einheiten_und_vorschau(client):
    test_client, _root = client
    antwort = test_client.get("/api/plugins/foerderplan/einheiten")
    assert antwort.status_code == 200
    einheit, = antwort.json["einheiten"]
    assert einheit["titel"] == "Rechenbausteine hybrid"
    assert einheit["einheit"] == "unterricht/mathematik/klasse-05/rechenbausteine-hybrid"
    baustein, = einheit["bausteine"]
    assert baustein["code"] == "a" and baustein["titel"] == "Baustein A: Stellentafel"
    assert [n["nummer"] for n in baustein["nummern"]] == [1, 2]
    assert baustein["nummern"][0]["titel"] == "Nullen als Platzhalter"

    vorschau = test_client.post("/api/plugins/foerderplan/vorschau", json=daten())
    assert vorschau.status_code == 200
    assert "[Förderbereich: Baustein A: Stellentafel]" in vorschau.json["qmd"]
    assert "Testkind Muster" in vorschau.json["qmd"]
    assert vorschau.headers["cache-control"] == "no-store"


def test_erzeugen_und_download_bleibt_privat(client):
    test_client, root = client
    antwort = test_client.post("/api/plugins/foerderplan/erzeugen", json={**daten(), "pdf": False})
    assert antwort.status_code == 200, antwort.text
    assert antwort.json["qmd"] == "foerderempfehlungen/foerderplaene/2026-12-28-testkind-muster.qmd"
    assert "pdf" not in antwort.json
    assert not (root / "build").exists()
    datei = test_client.get(antwort.json["dateien"]["qmd"])
    assert datei.status_code == 200
    assert "[Förderplan-Kopf: Testkind Muster" in datei.get_data(as_text=True)
    assert datei.headers["cache-control"] == "no-store"
    for url in ("/api/plugins/foerderplan/datei?name=../geheim&typ=pdf",
                "/api/plugins/foerderplan/datei?name=testkind&typ=exe",
                "/api/plugins/foerderplan/datei?name=fehlt&typ=pdf"):
        assert test_client.get(url).status_code == 400, url


def test_ungueltige_eingabe_wird_abgelehnt(client):
    test_client, _root = client
    kaputt = daten()
    kaputt["geheim"] = "x"
    assert test_client.post("/api/plugins/foerderplan/vorschau", json=kaputt).status_code == 400
    kaputt = daten()
    kaputt["diagnose"] = {}
    assert test_client.post("/api/plugins/foerderplan/erzeugen", json=kaputt).status_code == 400


@pytest.mark.skipif(not BEREIT, reason="Pandoc oder Typst fehlt")
def test_pdf_erzeugen_und_download(client):
    test_client, root = client
    antwort = test_client.post("/api/plugins/foerderplan/erzeugen", json={**daten(), "pdf": True})
    assert antwort.status_code == 200, antwort.text
    assert antwort.json["pdf"] == "foerderempfehlungen/foerderplaene/2026-12-28-testkind-muster.pdf"
    pdf = test_client.get(antwort.json["dateien"]["pdf"])
    assert pdf.status_code == 200 and pdf.data.startswith(b"%PDF")
    assert not (root / "build").exists()
    assert not list((root / "foerderempfehlungen").glob(".foerderplan-*"))
