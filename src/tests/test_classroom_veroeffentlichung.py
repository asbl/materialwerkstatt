"""Classroom-Maschinenzugang, Einsatzwahl und Vergleich vorbereiteter Klassenpakete."""

from copy import deepcopy
import json

import httpx
import pytest

from material_core.builds import BuildService
from material_ui.errors import InvalidInput
from material_ui.plugins.online import delivery, gemeinsam, publication


@pytest.mark.parametrize("status,revision", [(404, None), (401, "-"), (200, None), (200, "0" * 64)])
def test_unbestaetigter_stand_ist_keine_leere_klasse(monkeypatch, status, revision):
    def get(url, **kwargs):
        return httpx.Response(status, request=httpx.Request("GET", url),
                              headers={delivery.PREVIOUS_HEADER: revision} if revision else {},
                              json={"schema": 1, "klasse": "klasse-05", "stunden": []})

    monkeypatch.setattr(delivery.httpx, "get", get)
    with pytest.raises(InvalidInput):
        delivery.published_manifest(("https", "https://material.invalid", "test"), "klasse-05")


def test_einsatzwahl():
    daten = {"einsatz": [
        {"datum": "2025-03-01", "lerngruppe": "a", "material": "ab_a.qmd"},
        {"datum": "2025-03-01", "lerngruppe": "b", "material": "ab_b.qmd"},
        {"datum": "2025-03-02", "lerngruppe": "b", "material": "ab_b.qmd"},
    ]}
    with pytest.raises(ValueError, match="--datum"):
        gemeinsam.einsatz_waehlen(daten)
    assert gemeinsam.einsatz_waehlen(daten, "2025-03-01", "b") == ("2025-03-01", {"ab_b.qmd"})
    assert gemeinsam.einsatz_waehlen(daten, lerngruppe="a")[0] == "2025-03-01"
    with pytest.raises(ValueError, match="Kein passender"):
        gemeinsam.einsatz_waehlen(daten, "2025-03-02", "a")
    with pytest.raises(ValueError, match="Zukunft"):
        gemeinsam.einsatz_waehlen({"einsatz": [{"datum": "2999-01-01"}]})


@pytest.fixture
def paket(tmp_path):
    ziel = tmp_path / "klasse-05"
    (ziel / "material").mkdir(parents=True)
    (ziel / "material/a.pdf").write_bytes(b"alt")
    (ziel / "apps").mkdir()
    (ziel / "apps/a.html").write_bytes(b"app")
    stunde = {"datum": "2025-03-01", "einheit": "unterricht/thema",
              "material": [{"pdf": "material/a.pdf", "name": "ab_a.qmd", "lizenz": "eigen"}],
              "uebungen": [{"set": "eins", "app": "a.html", "titel_alt": "Test"}]}
    manifest = {"schema": 1, "klasse": ziel.name, "stunden": [stunde]}
    gemeinsam.paket_hashes(ziel, manifest)
    (ziel / "manifest.json").write_text(json.dumps(manifest))
    return ziel, manifest


def test_pruefung_mit_geteilter_loesung_und_veraltetem_release(paket, monkeypatch):
    ziel, manifest = paket
    material = manifest["stunden"][0]["material"]
    material.append(dict(material[0], zu="ab_b.qmd"))
    (ziel / "manifest.json").write_text(json.dumps(manifest))
    live = deepcopy(manifest)
    u = live["stunden"][0]["uebungen"][0]
    u["v"] = u["sha256"][:16]
    monkeypatch.setattr(delivery, "published_manifest", lambda *_: (live, "revision"))
    assert gemeinsam.pruefen(ziel, None) == live
    u["v"] = "alt"
    with pytest.raises(ValueError, match="App-Version"):
        gemeinsam.pruefen(ziel, None)
    u["v"] = u["sha256"][:16]
    live["stunden"][0]["material"][0]["sha256"] = "alt"
    with pytest.raises(ValueError, match="a.pdf"):
        gemeinsam.pruefen(ziel, None)
    (ziel / "material/a.pdf").write_bytes(b"anderer Stand")
    with pytest.raises(ValueError, match="Basispaket"):
        gemeinsam.paket_hashes(ziel, manifest)


def test_korrektur_ersetzt_bestehendes_pdf_nur_mit_freigabe(tmp_path, monkeypatch, paket):
    ziel, manifest = paket
    monkeypatch.chdir(tmp_path)
    ordner = tmp_path / "unterricht/thema"
    ordner.mkdir(parents=True)
    (ordner / "einheit.yaml").write_text(
        "einsatz:\n- {datum: 2025-03-01, material: ab_a.qmd}\n- {datum: 2025-03-02, material: ab_b.qmd}\n"
        "arbeitsblaetter_fertig: {ab_a.qmd: true}\n")
    (ordner / "online_uebungen.yaml").write_text("arbeitsblaetter: [ab_a.qmd, ab_b.qmd]\n")
    quelle = ordner / "ab_a.qmd"
    quelle.write_text("---\ntitle: A\nonline: true\nlizenz: eigen\n---\n")
    neu = tmp_path / "neu.pdf"
    neu.write_bytes(b"neu")
    monkeypatch.setattr(BuildService, "pdf_is_current", lambda *_: False)
    monkeypatch.setattr(BuildService, "find_pdf", lambda *_: neu)
    monkeypatch.setattr(publication, "vorschaubild", lambda *_: True)
    with pytest.raises(ValueError, match="zuerst bauen"):
        gemeinsam.material_aktualisieren(ziel, ordner, datum="2025-03-01")
    monkeypatch.setattr(BuildService, "pdf_is_current", lambda *_: True)
    gemeinsam.material_aktualisieren(ziel, ordner, datum="2025-03-01")
    assert (ziel / "material/a.pdf").read_bytes() == b"neu"
    daten = json.loads((ziel / "manifest.json").read_text())
    assert [m["sha256"] for m in daten["stunden"][0]["material"]] == [publication.file_hash(neu)]
    quelle.write_text("---\nonline: false\nlizenz: eigen\n---\n")
    with pytest.raises(ValueError, match="Freigabe"):
        gemeinsam.material_aktualisieren(ziel)


@pytest.mark.parametrize("name", ["klausur.qmd", "ab_loesungen.qmd", "ab_notiz.qmd", "ab_a-draft.qmd"])
def test_online_allein_genuegt_nicht_fuer_geschuetzte_materialien(tmp_path, name):
    with pytest.raises(ValueError, match="Freigabe"):
        gemeinsam.freigabe_pruefen(tmp_path / name, {"online": True, "lizenz": "eigen"})


def test_deklarierte_klausur_braucht_zusatzfreigabe(tmp_path):
    meta = {"online": True, "lizenz": "eigen", "kind": "Klausur"}
    with pytest.raises(ValueError, match="Freigabe"):
        gemeinsam.freigabe_pruefen(tmp_path / "ab_probe.qmd", meta)
    gemeinsam.freigabe_pruefen(tmp_path / "ab_probe.qmd", dict(meta, online_klausur=True))
