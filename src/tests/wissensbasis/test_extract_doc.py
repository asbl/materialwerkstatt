from __future__ import annotations

import pytest

from wissensbasis import extract
from wissensbasis.extract import TEXT_FORMATS, _doc_paragraphs, extract_text


def _fake_tool(directory, name: str, text: str):
    """A stand-in for antiword/catdoc that prints `text` like the real tools print the document."""
    path = directory / name
    path.write_text(f"#!/bin/sh\ncat <<'DOC'\n{text}\nDOC\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def test_doc_is_a_text_format():
    assert "doc" in TEXT_FORMATS
    assert "doc" not in extract.OCR_FORMATS


def test_doc_uses_the_longer_of_both_extractors(project, tmp_path, monkeypatch):
    document = project / "quellen-testfach" / "arbeitsblatt.doc"
    document.write_bytes(b"\xd0\xcf\x11\xe0 word document")
    short = _fake_tool(tmp_path, "shortdoc", "Nur ein Satz.")
    long = _fake_tool(tmp_path, "longdoc", "Erster Satz.\nZweiter Satz.\nDritter Satz.")
    monkeypatch.setattr(extract, "DOC_TEXT_TOOLS", ((str(short),), (str(long),)))

    assert _doc_paragraphs(document) == ["Erster Satz.", "Zweiter Satz.", "Dritter Satz."]


def test_doc_text_lands_in_the_text_cache(project, tmp_path, monkeypatch):
    document = project / "quellen-testfach" / "arbeitsblatt.doc"
    document.write_bytes(b"\xd0\xcf\x11\xe0 word document")
    tool = _fake_tool(tmp_path, "doc", "Grundvorstellung zur Bruchzahl.")
    monkeypatch.setattr(extract, "DOC_TEXT_TOOLS", ((str(tool),),))

    result = extract_text("quellen-testfach/arbeitsblatt.doc", "doc")

    assert result["einheit"] == "abschnitt"
    assert result["seiten"] == ["Grundvorstellung zur Bruchzahl."]


def test_missing_doc_extractor_says_what_to_install(project, monkeypatch):
    document = project / "quellen-testfach" / "arbeitsblatt.doc"
    document.write_bytes(b"\xd0\xcf\x11\xe0 word document")
    monkeypatch.setattr(extract, "DOC_TEXT_TOOLS", (("gibtesnicht-doc-extraktor",),))

    with pytest.raises(RuntimeError, match="antiword oder catdoc"):
        _doc_paragraphs(document)

    assert "antiword oder catdoc" in extract_text("quellen-testfach/arbeitsblatt.doc", "doc")["fehler"]
