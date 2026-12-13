from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pymupdf

from material_core import material_suche
import project_tasks


def _pdf_mit_text(pfad: Path, texte: list[str]) -> None:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open() as dokument:
        for text in texte:
            dokument.new_page().insert_text((72, 72), text)
        dokument.save(pfad)


def _wissen_aufbauen(tmp_path: Path) -> None:
    _pdf_mit_text(
        tmp_path / "wissen/arbeitsblatt/mathematik/klasse-05/rechenbausteine/malkreuz.pdf",
        ["Punktefeld und Malkreuz", "Uebung: 6 mal 7"],
    )
    _pdf_mit_text(tmp_path / "wissen/mathematik/curriculum/curriculum.pdf", ["Jahrgangsstufe 10"])
    registry = {
        "version": 1,
        "eintraege": {
            "aaa": {
                "erschlossen": "2026-10-22T08:00:00+00:00",
                "pfad": "arbeitsblatt/mathematik/klasse-05/rechenbausteine/malkreuz.pdf",
            },
            "bbb": {
                "erschlossen": "2026-10-22T08:01:00+00:00",
                "pfad": "mathematik/curriculum/curriculum.pdf",
            },
        },
    }
    (tmp_path / "wissen/_pdf-erschliessung.json").write_text(json.dumps(registry), encoding="utf-8")


def test_index_baut_und_sucht(tmp_path):
    _wissen_aufbauen(tmp_path)

    index = material_suche.baue_index(tmp_path / "wissen")

    assert set(index["dokumente"]) == {
        "arbeitsblatt/mathematik/klasse-05/rechenbausteine/malkreuz.pdf",
        "mathematik/curriculum/curriculum.pdf",
    }
    treffer = material_suche.suche(index, "malkreuz")
    assert len(treffer) == 1
    assert treffer[0].pfad == "arbeitsblatt/mathematik/klasse-05/rechenbausteine/malkreuz.pdf"
    assert treffer[0].seite == 1
    assert "Punktefeld" in treffer[0].ausschnitt


def test_suche_ist_grossklein_unempfindlich_und_limitiert(tmp_path):
    _wissen_aufbauen(tmp_path)
    index = material_suche.baue_index(tmp_path / "wissen")

    treffer = material_suche.suche(index, "MALKREUZ")
    assert len(treffer) == 1
    assert material_suche.suche(index, "nichtvorhanden") == []
    assert material_suche.suche(index, "") == []


def test_index_vermerkt_seiten_ohne_text(tmp_path):
    _pdf_mit_text(tmp_path / "wissen/arbeitsblatt/mathematik/klasse-05/rechenbausteine/scan.pdf", ["", ""])
    registry = {
        "version": 1,
        "eintraege": {
            "ccc": {
                "erschlossen": "2026-10-22T08:02:00+00:00",
                "pfad": "arbeitsblatt/mathematik/klasse-05/rechenbausteine/scan.pdf",
            },
        },
    }
    (tmp_path / "wissen/_pdf-erschliessung.json").write_text(json.dumps(registry), encoding="utf-8")

    index = material_suche.baue_index(tmp_path / "wissen")

    dokument = index["dokumente"]["arbeitsblatt/mathematik/klasse-05/rechenbausteine/scan.pdf"]
    assert dokument["ohne_text"] == 2


def test_lade_index_roundtrip(tmp_path):
    _wissen_aufbauen(tmp_path)
    material_suche.baue_index(tmp_path / "wissen")

    index = material_suche.lade_index(tmp_path)

    assert index is not None
    assert "malkreuz" in index["dokumente"]["arbeitsblatt/mathematik/klasse-05/rechenbausteine/malkreuz.pdf"]["seiten"][0].lower()
    assert index["dokumente"]["mathematik/curriculum/curriculum.pdf"]["seiten_normalisiert"] == ["jahrgangsstufe 10"]


def test_alter_index_wird_einmal_normalisiert_und_behaelt_originaltext(tmp_path, monkeypatch):
    text = "a\u0308" * 100 + " Bru\u0308che"
    path = material_suche.index_pfad(tmp_path)
    path.parent.mkdir()
    path.write_text(json.dumps({"version": 2, "dokumente": {"quelle.pdf": {"seiten": [text]}}}))
    index = material_suche.lade_index(tmp_path)
    assert "normalisierung" not in json.loads(path.read_text())
    assert material_suche.lade_index(tmp_path, migrieren=True) == index
    assert json.loads(path.read_text()) == index
    index = material_suche.lade_index(tmp_path)
    normalize = material_suche.normalize_query
    queries = []

    def track(value):
        queries.append(value)
        return normalize(value)

    monkeypatch.setattr(material_suche, "normalize_query", track)
    [hit] = material_suche.suche(index, "BRUECHE")
    assert "Bru\u0308che" in hit.ausschnitt
    assert material_suche.suche(index, "BRÜCHE") == [hit]
    assert queries == ["BRUECHE", "BRÜCHE"]


def test_material_suche_task_findet_treffer(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(project_tasks, "ROOT_DIR", tmp_path)
    _wissen_aufbauen(tmp_path)

    project_tasks.material_suche_task.body(None, "malkreuz")

    ausgabe = capsys.readouterr().out
    assert "malkreuz.pdf" in ausgabe
    assert "Seite 1" in ausgabe


def test_material_suche_task_ohne_treffer(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(project_tasks, "ROOT_DIR", tmp_path)
    _wissen_aufbauen(tmp_path)

    project_tasks.material_suche_task.body(None, "nichtvorhanden")

    assert "Keine Treffer." in capsys.readouterr().out


def _scan_ohne_text(pfad: Path, seiten: int = 2) -> None:
    """Bildseite ohne Textebene, wie ein Scan."""
    pfad.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open() as dokument:
        for _ in range(seiten):
            dokument.new_page()
        dokument.save(pfad)


def test_index_fuellt_scans_aus_dem_zwischenspeicher(tmp_path):
    _scan_ohne_text(tmp_path / "wissen/arbeitsblatt/mathematik/klasse-06/winkel/scan.pdf", 2)
    registry = {
        "version": 1,
        "eintraege": {"abc": {"erschlossen": "2026-12-05T10:00:00+00:00",
                              "pfad": "arbeitsblatt/mathematik/klasse-06/winkel/scan.pdf"}},
    }
    (tmp_path / "wissen").mkdir(exist_ok=True)
    (tmp_path / "wissen" / "_pdf-erschliessung.json").write_text(json.dumps(registry), encoding="utf-8")
    cache = tmp_path / "wissen" / ".cache" / "text"
    cache.mkdir(parents=True)
    (cache / "abc.jsonl").write_text(
        json.dumps({"p": 1, "t": "Winkel messen mit dem Geodreieck", "ocr": True}) + "\n"
        + json.dumps({"p": 2, "t": "Uebung 4 Gradzahl ablesen", "ocr": True}) + "\n",
        encoding="utf-8")

    index = material_suche.baue_index(tmp_path / "wissen")

    seiten = index["dokumente"]["arbeitsblatt/mathematik/klasse-06/winkel/scan.pdf"]["seiten"]
    assert seiten == ["Winkel messen mit dem Geodreieck", "Uebung 4 Gradzahl ablesen"]


def test_index_laesst_vorhandene_textebene_unveraendert(tmp_path):
    _pdf_mit_text(tmp_path / "wissen/arbeitsblatt/x/text.pdf", ["Klassenarbeit Brueche"])
    registry = {"version": 1,
                "eintraege": {"abc": {"pfad": "arbeitsblatt/x/text.pdf", "erschlossen": "2026-12-05"}}}
    (tmp_path / "wissen").mkdir(exist_ok=True)
    (tmp_path / "wissen" / "_pdf-erschliessung.json").write_text(json.dumps(registry), encoding="utf-8")
    cache = tmp_path / "wissen" / ".cache" / "text"
    cache.mkdir(parents=True)
    (cache / "abc.jsonl").write_text(json.dumps({"p": 1, "t": "veralteter Erkennungstext"}) + "\n",
                                     encoding="utf-8")

    index = material_suche.baue_index(tmp_path / "wissen")

    assert index["dokumente"]["arbeitsblatt/x/text.pdf"]["seiten"] == ["Klassenarbeit Brueche"]


def test_index_enthaelt_quellen_der_wissensbasis_aus_dem_zwischenspeicher(tmp_path, monkeypatch, capsys):
    """Fachdidaktik-Quellen (Manifest pro Fach) sind ueber ihren Text-Zwischenspeicher durchsuchbar,
    auch wenn das PDF selbst keine Textebene hat."""
    _wissen_aufbauen(tmp_path)
    manifest = {
        "dokumente": [
            {"pfad": "ressourcen/quellen/mathematik/buch/scan.pdf", "sha256": "def", "id": "buch-scan",
             "format": "pdf", "text": {"status": "ok", "einheit": "seite", "ocr_seiten": 2}},
            {"pfad": "ressourcen/quellen/mathematik/buch/kopie.pdf", "sha256": "def", "id": "buch-kopie",
             "format": "pdf", "duplikat_von": "buch-scan"},
            {"pfad": "ressourcen/quellen/mathematik/notiz.docx", "sha256": "ghi", "id": "notiz",
             "format": "docx", "text": {"status": "ok", "einheit": "abschnitt"}},
        ],
    }
    system = tmp_path / "wissen" / "mathematik" / "_system"
    system.mkdir(parents=True)
    (system / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    cache = tmp_path / "wissen" / ".cache" / "text"
    cache.mkdir(parents=True)
    (cache / "def.jsonl").write_text(
        json.dumps({"p": 1, "t": "Titelseite", "ocr": True}) + "\n"
        + json.dumps({"p": 2, "t": "when hands go up\nbrains go down", "ocr": True}) + "\n",
        encoding="utf-8",
    )
    (cache / "ghi.jsonl").write_text(json.dumps({"p": 1, "t": "Abschnitt mit Malkreuz"}) + "\n", encoding="utf-8")

    index = material_suche.baue_index(tmp_path / "wissen")

    assert "ressourcen/quellen/mathematik/buch/kopie.pdf" not in index["dokumente"]
    quelle = index["dokumente"]["ressourcen/quellen/mathematik/buch/scan.pdf"]
    assert quelle["quelle"] == "mathematik/buch-scan" and quelle["ohne_text"] == 0
    treffer = material_suche.suche(index, "hands go up brains")
    assert [(t.pfad, t.seite, t.einheit) for t in treffer] == [("ressourcen/quellen/mathematik/buch/scan.pdf", 2, "seite")]
    assert {t.pfad for t in material_suche.suche(index, "malkreuz")} == {
        "arbeitsblatt/mathematik/klasse-05/rechenbausteine/malkreuz.pdf",
        "ressourcen/quellen/mathematik/notiz.docx",
    }

    monkeypatch.setattr(project_tasks, "ROOT_DIR", tmp_path)
    project_tasks.material_suche_task.body(None, "Abschnitt mit")
    assert "notiz.docx · Abschnitt 1" in capsys.readouterr().out


def test_veralteter_index_wird_neu_gebaut(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(project_tasks, "ROOT_DIR", tmp_path)
    _wissen_aufbauen(tmp_path)
    material_suche.index_pfad(tmp_path).parent.mkdir(parents=True, exist_ok=True)
    material_suche.index_pfad(tmp_path).write_text(json.dumps({"version": 1, "dokumente": {}}), encoding="utf-8")

    project_tasks.material_suche_task.body(None, "malkreuz")

    assert "malkreuz.pdf" in capsys.readouterr().out
