from pathlib import Path

import pymupdf
import pytest

from material_core.typst_shortcuts import convert, migrate, replacements
from material_ui.diagnostics import convention_issues


def fence(command):
    return f"```{{=typst}}\n{command}\n```"


def test_columns_and_diagnostics():
    text = "\n\n".join([fence("#columns(2, gutter: 9mm)["), "Links", fence("#colbreak()"), "Rechts", fence("]")])
    result = convert(text, replacements(text))
    assert result == '::: {.aufgabenraster spalten="2" spaltenabstand="9mm"}\n\n- Links\n\n- Rechts\n\n:::'
    assert not replacements(result)
    assert "aufgabenraster" in convention_issues(Path("ab_probe.qmd"), text)[0]["title"]


def test_shared_grid_boundary_and_line_endings():
    opening = "#grid(columns: (1fr, 34mm), gutter: 2mm, align: horizon, ["
    cells = ["Links", fence("], ["), "Rechts"]
    text = "\r\n\r\n".join([fence(opening), *cells, fence("])\n" + opening), *cells, fence("])"), "Ende"])
    text = text.replace("\r\n", "\n").replace("\n", "\r\n")
    result = convert(text, replacements(text))
    assert result.count('breiten="1fr,34mm"') == result.count('ausrichtung="mitte"') == 2
    assert "```" not in result and "\n" not in result.replace("\r\n", "")
    assert not replacements(text.rsplit("Rechts", 1)[0])


@pytest.mark.parametrize("template", ["<!--\n{}\n-->", "````markdown\n{}\n````", "---\nexample: |\n{}\n---\n"])
def test_ignores_examples(template):
    assert not replacements(template.format(fence("#pagebreak()")))


@pytest.mark.parametrize(("opening", "closing", "expected"), [
    ('#merk("Beispiel")[', ']', 'merke titel="Beispiel"'),
    ('#align(center, block(width: 42mm)[', '])', 'asset-center breite="42mm"'),
])
def test_nested_div_directly_after_header(opening, closing, expected):
    header = "---\ntitle: Test\n---\n"
    body = "::: {.columns}\nBeispiel\n:::"
    text = header + "\n\n".join([fence(opening), body, fence(closing)])
    assert convert(text, replacements(text)) == header + ":::: {." + expected + "}\n\n" + body + "\n\n::::"


def test_dry_run_does_not_render_or_write(tmp_path, monkeypatch, capsys):
    import project_tasks

    source = tmp_path / "unterricht/ab_test.qmd"
    source.parent.mkdir()
    source.write_text(fence("#pagebreak()"))
    monkeypatch.setattr(project_tasks, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(project_tasks, "_is_configured_qmd_source", lambda path: True)
    monkeypatch.setattr(project_tasks.BuildService, "build_document", lambda *args, **kwargs: pytest.fail("Render"))
    project_tasks.shortcuts_migrieren.body(None, "unterricht", probelauf=True)
    assert "Zeile 1: Seitenumbruch" in capsys.readouterr().out
    assert source.read_text() == fence("#pagebreak()")


@pytest.mark.parametrize("case", ["same", "changed", "extra", "raster", "concurrent", "error"])
def test_only_equal_pdfs_replace_unchanged_sources(tmp_path, case):
    source = tmp_path / "blatt.qmd"
    source.write_text("original")

    def render(text, path):
        with pymupdf.open() as document:
            page = document.new_page()
            page.insert_text((50, 50), text if case == "changed" else "gleich")
            if text == "candidate":
                if case == "error":
                    raise ValueError("Build fehlgeschlagen")
                if case == "extra":
                    document.new_page()
                if case == "raster":
                    page.draw_line((50, 60), (100, 60))
                if case == "concurrent":
                    source.write_text("external")
            document.save(path)

    if case in {"error", "concurrent"}:
        with pytest.raises(ValueError):
            migrate(source, "original", "candidate", render, tmp_path)
    else:
        pages = migrate(source, "original", "candidate", render, tmp_path)
        assert pages == {"same": [], "extra": [2]}.get(case, [1])
    assert source.read_text() == {"same": "candidate", "concurrent": "external"}.get(case, "original")
    assert not list(tmp_path.glob(".shortcuts-*"))
