import shutil
import subprocess

import pymupdf
import pytest

from material_core.builds import BuildService
from material_core.pandoc_typst import SKYLIGHTING


def _pandoc_highlights_typst() -> bool:
    """Ältere Pandoc-Versionen setzen Typst-Code nativ, ohne die Makros der Vorlage."""
    result = subprocess.run(["pandoc", "-t", "typst", SKYLIGHTING], input="`x`", text=True, capture_output=True)
    return "NormalTok" in result.stdout


@pytest.mark.skipif(not all(shutil.which(exe) for exe in ("pandoc", "typst")), reason="Pandoc und Typst benötigt")
def test_default_build_keeps_typst_partials_includes_and_pagebreak(tmp_path, monkeypatch):
    monkeypatch.delenv("MATERIAL_RENDERER", raising=False)
    monkeypatch.setenv("QUARTO", "/kein/quarto")
    (tmp_path / "layout.typst").write_text(
        "$smoke-partial.typst()$\n\n$for(header-includes)$\n$header-includes$\n$endfor$\n\n$body$",
        encoding="utf-8",
    )
    (tmp_path / "smoke-partial.typst").write_text(
        '#let partial-text = [Aus dem Partial]\n'
        '#let NormalTok(value) = [Code: #value]\n'
        '#let Skylighting(lines) = block(lines.join(linebreak()))',
        encoding="utf-8",
    )
    (tmp_path / "header.typ").write_text("#let header-text = [Aus dem Include]", encoding="utf-8")
    (tmp_path / "_quarto.yml").write_text(
        "format:\n  typst:\n    include-in-header: header.typ\n", encoding="utf-8"
    )
    source = tmp_path / "blatt.qmd"
    text = (
        "---\nformat:\n  typst:\n    template: layout.typst\n    output-file: druck.pdf\n---\n\n"
        "## Erste Seite\n\n```{=typst}\n#partial-text #header-text\n```\n\n"
        "{{< pagebreak >}}\n\n## Zweite Seite\n\n`Testcode`\n"
    )
    source.write_text(text, encoding="utf-8")

    service = BuildService(tmp_path, subprocess.run)
    result = service.build_document(source)

    assert result.pdf_path == tmp_path / "build/pdf/druck.pdf"
    assert result.command[1] == "compile"
    with pymupdf.open(result.pdf_path) as document:
        assert len(document) == 2
        assert "Aus dem Partial Aus dem Include" in document[0].get_text()
        assert "Zweite Seite" in document[1].get_text()
        code = "Code: Testcode" if _pandoc_highlights_typst() else "Testcode"
        assert code in document[1].get_text()
    assert source.read_text(encoding="utf-8") == text
    assert not list(tmp_path.glob(".material-render-*"))
