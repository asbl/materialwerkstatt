import base64
import os
import shutil
from pathlib import Path

import pytest
from ruamel.yaml import YAML

from material_core import foerderplanung

ROOT = Path(__file__).resolve().parents[2]
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
BEREIT = shutil.which("pandoc") is not None and shutil.which("typst") is not None


@pytest.fixture
def umgebung(tmp_path):
    unit = tmp_path / "unterricht/mathematik/klasse-05/rechenbausteine-hybrid"
    unit.mkdir(parents=True)
    (unit / "a-stellentafel-selbstdiagnose.qmd").write_text(
        '---\ntitle: "Baustein A: Stellentafel – Selbstdiagnose"\n---\n\n## 1 Nullen\n', encoding="utf-8")
    (unit / "a-stellentafel-foerderung.qmd").write_text(
        '---\ntitle: "Förderung A: Stellentafel"\n---\n\n## 1 Nullen als Platzhalter\n\n## 2 Zahlen vergleichen\n',
        encoding="utf-8")
    (unit / "a-stellentafel-selbstdiagnose.test.yaml").write_text(
        "titel: Test\nthema: Rechenbausteine\nueben:\n"
        "  1: {app: a8_stellenwert, modus: buendeln, stufe: 4}\n"
        "  2: {app: a9_vergleichen, modus: ordnen, stufe: 5}\n", encoding="utf-8")
    (unit / "b-zahlenstrahl-selbstdiagnose.qmd").write_text(
        '---\ntitle: "Baustein B: Zahlenstrahl – Selbstdiagnose"\n---\n', encoding="utf-8")
    (unit / "b-zahlenstrahl-foerderung.qmd").write_text(
        '---\ntitle: "Förderung B: Zahlenstrahl"\n---\n\n## 1 Eintragen\n', encoding="utf-8")
    assets = tmp_path / "foerderempfehlungen/foerderplaene/assets"
    assets.mkdir(parents=True)
    (assets / "cws-logo.png").write_bytes(PNG)
    daten = {
        "schema": 1, "name": "Testkind Muster", "klasse": "5a", "schuljahr": "2026/27",
        "lehrkraft": "Test Lehrkraft", "fach": "Mathematik", "datum": "2026-12-28",
        "einheit": "unterricht/mathematik/klasse-05/rechenbausteine-hybrid",
        "diagnose": {"a": [2, 1], "b": [1]},
    }
    datei = tmp_path / "foerderempfehlungen/klasse-05/testkind.yaml"
    datei.parent.mkdir(parents=True)
    with datei.open("w", encoding="utf-8") as ausgabe:
        YAML().dump(daten, ausgabe)
    return tmp_path, daten, datei


def test_lade_und_erzeuge_qmd(umgebung):
    root, daten, datei = umgebung
    geladen = foerderplanung.lade(datei, root)
    text = foerderplanung.erstelle_qmd(geladen, root)

    assert text.startswith("---\ntitle: \"Förderplan Testkind Muster\"")
    assert "template: foerderplan-template.typst" in text
    assert "output-file: 2026-12-28-testkind-muster.pdf" in text
    assert "[Förderplan-Kopf: Testkind Muster | 5a | 2026/27 | Test Lehrkraft | Mathematik | 2026-12-28]" in text
    assert "[Förderbereich: Baustein A: Stellentafel]" in text
    assert "Nr. 1 Nullen als Platzhalter, Nr. 2 Zahlen vergleichen" in text
    assert "Förderung A: Stellentafel (Nr. 1, Nr. 2)" in text
    assert "Online-Übungen: Nr. 1: a8_stellenwert (buendeln, 4) · Nr. 2: a9_vergleichen (ordnen, 5)" in text
    assert "[Förderbereich: Baustein B: Zahlenstrahl]" in text
    assert text.count("[Förderbereich:") == 3
    assert "[Förderbereich: Weiterarbeit]" in text and text.endswith("[Unterschriften]\n")


def test_schreibe_nur_im_privaten_bereich(umgebung):
    root, daten, _ = umgebung
    ziele = foerderplanung.schreibe(daten, root)
    qmd = ziele["qmd"]
    assert qmd == root / "foerderempfehlungen/foerderplaene/2026-12-28-testkind-muster.qmd"
    assert qmd.is_file() and oct(qmd.stat().st_mode & 0o777) == "0o600"
    assert "pdf" not in ziele
    assert not (root / "build").exists()


@pytest.mark.parametrize("change", ["outside", "unknown", "missing", "schema", "einheit", "number", "code"])
def test_ungueltige_eingaben(umgebung, change):
    root, daten, datei = umgebung
    if change == "outside":
        pfad = root / "unterricht/plan.yaml"
        with pfad.open("w", encoding="utf-8") as ausgabe:
            YAML().dump(daten, ausgabe)
        with pytest.raises(ValueError, match="foerderempfehlungen"):
            foerderplanung.lade(pfad, root)
        return
    if change == "unknown":
        daten["geheim"] = "x"
    elif change == "missing":
        del daten["klasse"]
    elif change == "schema":
        daten["schema"] = True
    elif change == "einheit":
        daten["einheit"] = "../foerderempfehlungen"
    elif change == "number":
        daten["diagnose"]["a"] = [99]
    elif change == "code":
        daten["diagnose"]["lang"] = [1]
    with datei.open("w", encoding="utf-8") as ausgabe:
        YAML().dump(daten, ausgabe)
    with pytest.raises(ValueError):
        geladen = foerderplanung.lade(datei, root)
        if change == "number":
            foerderplanung.erstelle_qmd(geladen, root)


def test_fehlende_nummer_im_foerderblatt_wird_gemeldet(umgebung):
    root, daten, _ = umgebung
    daten["diagnose"]["a"] = [3]
    with pytest.raises(ValueError, match="Nummer 3"):
        foerderplanung.erstelle_qmd(daten, root)


@pytest.mark.skipif(not BEREIT, reason="Pandoc oder Typst fehlt")
def test_pdf_wird_privat_gerendert(umgebung):
    import pymupdf

    root, daten, _ = umgebung
    ziele = foerderplanung.schreibe(daten, root, pdf=True)
    assert ziele["pdf"].is_file() and ziele["pdf"].read_bytes().startswith(b"%PDF")
    with pymupdf.open(ziele["pdf"]) as dokument:
        text = "".join(seite.get_text() for seite in dokument)
    assert "Förderplan" in text and "Testkind Muster" in text
    assert "Baustein A: Stellentafel" in text
    assert not (root / "build").exists()
    assert not list((root / "foerderempfehlungen").glob(".foerderplan-*"))
