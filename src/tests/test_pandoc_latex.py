from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import subprocess
from threading import Barrier

from material_core.builds import BuildFailure, BuildService
from material_core.layout import compare_pdf_layout
from material_core.pandoc_latex import resolve_latex
import pymupdf
import pytest


def test_resolve_latex_keeps_include_origins_and_frozen_filter(tmp_path):
    source = tmp_path / "unit" / "doc.qmd"
    source.parent.mkdir()
    for path in ("exam.lua", "layout.tex", "project.tex", "unit/header.tex", "unit/exam.lua"):
        (tmp_path / path).touch()
    (tmp_path / "_quarto.yml").write_text(
        "filters: [exam.lua]\nformat:\n  pdf:\n    template: layout.tex\n"
        "    include-in-header: project.tex\n  typst: {}\n"
    )
    (source.parent / "_metadata.yml").write_text(
        "filters: [exam.lua]\nformat:\n  pdf:\n    include-in-header: header.tex\n"
    )

    inputs = resolve_latex(tmp_path, source, "---\nformat: pdf\n---\n# Inhalt")
    assert inputs.template == tmp_path / "layout.tex"
    assert inputs.filters == [source.parent / "exam.lua"]
    assert inputs.includes == {"include-in-header": [tmp_path / "project.tex", source.parent / "header.tex"]}
    assert resolve_latex(tmp_path, source, "---\nformat: typst\n---\n") is None
    assert resolve_latex(tmp_path, source, "{{< include missing.qmd >}}") is None


def test_render_signature_tracks_imported_pdf_and_tex_includes(tmp_path):
    source = tmp_path / "doc.qmd"
    text = r"\input{stil}" + "\n" + r"\includepdf[pages=1]{Original mit Leerzeichen.pdf}"
    source.write_text(text)
    style = tmp_path / "stil.tex"
    pdf = tmp_path / "Original mit Leerzeichen.pdf"
    style.write_text("Layout")
    pdf.write_bytes(b"PDF 1")
    service = BuildService(tmp_path, subprocess.run)
    initial = service.render_signature(source, text)
    pdf.write_bytes(b"PDF 2")
    changed = service.render_signature(source, text)
    assert changed != initial
    style.write_text("Neues Layout")
    assert service.render_signature(source, text) != changed


def test_direct_build_resolves_header_in_parent_directory_and_tracks_its_changes(tmp_path):
    source = tmp_path / "thema" / "blaetter" / "blatt.qmd"
    source.parent.mkdir(parents=True)
    text = "---\nformat:\n  pdf:\n    include-in-header: header.tex\n---\n# Inhalt"
    source.write_text(text)
    header = source.parent.parent / "header.tex"
    header.write_text("Layout")
    inputs = resolve_latex(tmp_path, source, text)
    assert inputs.includes == {"include-in-header": [header]}
    service = BuildService(tmp_path, subprocess.run)
    initial = service.render_signature(source, text)
    header.write_text("Neues Layout")
    assert service.render_signature(source, text) != initial


def test_direct_build_publishes_pdf_and_uses_multiple_latex_passes(tmp_path, monkeypatch):
    monkeypatch.setenv("MATERIAL_RENDERER", "pandoc")
    source = tmp_path / "doc.qmd"
    source.write_text("---\nformat:\n  pdf:\n    output-file: ausgabe.pdf\n---\n# Inhalt\n")
    calls = []

    def runner(command, **kwargs):
        calls.append(command[0])
        target = Path(command[-1])
        if command[0] == "pandoc":
            assert kwargs["cwd"] == tmp_path
            assert "# Inhalt" in kwargs["input"]
            target.write_text("LaTeX")
        else:
            assert command[0] == "pdflatex"
            assert str(target.parent) in kwargs["env"]["TEXINPUTS"]
            with pymupdf.open() as pdf:
                pdf.new_page()
                pdf.save(target.with_suffix(".pdf"))
        return subprocess.CompletedProcess(command, 0, stdout="")

    service = BuildService(tmp_path, runner)
    result = service.build_document(source)
    assert calls == ["pandoc", "pdflatex", "pdflatex"]
    assert result.pdf_path == tmp_path / "build/pdf/ausgabe.pdf"
    assert (service.build_dir(source) / "doc.tex").read_text() == "LaTeX"
    assert service.pdf_is_current(source)
    monkeypatch.setenv("MATERIAL_RENDERER", "auto")
    assert not service.pdf_is_current(source)


def test_direct_beamer_keeps_slide_level_and_beamer_link_defaults(tmp_path, monkeypatch):
    monkeypatch.setenv("MATERIAL_RENDERER", "pandoc")
    source = tmp_path / "deck.qmd"
    source.write_text("---\nslide-level: 2\nformat:\n  beamer:\n    aspectratio: 169\n---\n\n## Folie")
    inputs = resolve_latex(tmp_path, source, source.read_text())
    assert inputs.writer == "beamer"
    assert inputs.metadata["aspectratio"] == 169
    assert "colorlinks" not in inputs.metadata

    def runner(command, **kwargs):
        target = Path(command[-1])
        if command[0] == "pandoc":
            assert "--to=beamer" in command
            assert command[command.index("--slide-level") + 1] == "2"
            target.write_text("Beamer")
        else:
            with pymupdf.open() as pdf:
                pdf.new_page()
                pdf.save(target.with_suffix(".pdf"))
        return subprocess.CompletedProcess(command, 0, stdout="")

    assert BuildService(tmp_path, runner).build_document(source).pdf_path.is_file()


@pytest.mark.skipif(not shutil.which("pandoc"), reason="Pandoc fehlt")
def test_direct_html_and_pdf_build_publish_together_and_track_html(tmp_path, monkeypatch):
    import project_tasks

    monkeypatch.setenv("MATERIAL_RENDERER", "pandoc")
    monkeypatch.setattr(project_tasks, "ROOT_DIR", tmp_path)
    source = tmp_path / "unit" / "blatt.qmd"
    source.parent.mkdir()
    (source.parent / "bild.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"><circle r="1"/></svg>'
    )
    source.write_text(
        "---\ntitle: Unterricht\nformat:\n  html:\n    toc: true\n  pdf: {}\n---\n"
        "\n## Aufgabe\n\n![Bild](bild.svg)\n\n[Datei](anhang.txt) und [Abschnitt](#aufgabe).\n"
    )
    with pymupdf.open() as pdf:
        pdf.new_page()
        pdf_bytes = pdf.tobytes()
    reject_html = False

    def runner(command, **kwargs):
        target = Path(command[-1])
        if "--to=html5" in command:
            if reject_html:
                return subprocess.CompletedProcess(command, 1, stdout="HTML-Fehler")
            return subprocess.run(command, **kwargs)
        if "--to=latex" in command:
            target.write_text("LaTeX")
        else:
            target.with_suffix(".pdf").write_bytes(pdf_bytes)
        return subprocess.CompletedProcess(command, 0, stdout="")

    service = BuildService(tmp_path, runner)
    result = service.build_document(source)
    assert result.html_path == tmp_path / "build" / "artefakte" / "unit" / "blatt.html"
    html = result.html_path.read_text()
    assert 'id="TOC"' in html
    assert 'src="data:image/svg+xml' in html
    assert 'href="../../../unit/anhang.txt"' in html
    assert 'href="#aufgabe"' in html
    assert 'href="../../pdf/unit/blatt.pdf"' in html
    assert service.pdf_is_current(source)
    manifest = {}
    project_tasks._manifest_eintrag_setzen(manifest, source, result.source_revision, result.pdf_path)
    assert project_tasks._build_ist_aktuell(manifest, source)

    # Die veröffentlichte PDF kann bereits die Druckempfehlung /Duplex enthalten.
    published_pdf = result.pdf_path.read_bytes()
    reject_html = True
    with pytest.raises(BuildFailure) as failure:
        service.build_document(source)
    assert "HTML-Fehler" in failure.value.result.stdout
    assert result.html_path.read_text() == html
    assert result.pdf_path.read_bytes() == published_pdf
    result.html_path.unlink()
    assert service.pdf_is_current(source) is False
    assert not project_tasks._build_ist_aktuell(manifest, source)


def test_pandoc_error_is_not_retried(tmp_path, monkeypatch):
    monkeypatch.setenv("MATERIAL_RENDERER", "pandoc")
    source = tmp_path / "doc.qmd"
    source.write_text("# Inhalt")

    def runner(command, **kwargs):
        assert command[0] == "pandoc"
        return subprocess.CompletedProcess(command, 1, stdout="Fehler im Filter")

    with pytest.raises(BuildFailure) as failure:
        BuildService(tmp_path, runner).build_document(source)
    assert failure.value.result.stdout == "Fehler im Filter"


def test_direct_builds_overlap_in_separate_directories(tmp_path, monkeypatch):
    pytest.importorskip("fcntl")
    monkeypatch.setenv("MATERIAL_RENDERER", "pandoc")
    sources = [tmp_path / "doc-a.qmd", tmp_path / "doc-b.qmd"]
    for source in sources:
        source.write_text(f"# {source.stem}")
    both_running = Barrier(2, timeout=5)
    workdirs = []
    with pymupdf.open() as pdf:
        pdf.new_page()
        pdf_bytes = pdf.tobytes()

    def runner(command, **kwargs):
        target = Path(command[-1])
        if command[0] == "pandoc":
            workdirs.append(target.parent)
            both_running.wait()
            target.write_text("LaTeX")
        else:
            target.with_suffix(".pdf").write_bytes(pdf_bytes)
        return subprocess.CompletedProcess(command, 0, stdout="")

    service = BuildService(tmp_path, runner)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(service.build_document, sources))
    assert len(set(workdirs)) == 2
    assert all(result.pdf_path.is_file() for result in results)


@pytest.mark.skipif(not all(shutil.which(exe) for exe in ("pandoc", "rsvg-convert")),
                    reason="Pandoc und rsvg-convert fehlen")
def test_direct_build_saves_figures_from_the_lua_media_bag(tmp_path, monkeypatch):
    monkeypatch.setenv("MATERIAL_RENDERER", "pandoc")
    source = tmp_path / "figure.qmd"
    source.write_text("---\nfilters: [exam.lua]\n---\n\n[Einheitskreis 45]\n")
    bundled_filter = Path(__file__).resolve().parents[1] / "support/filters/exam.lua"
    shutil.copyfile(bundled_filter, tmp_path / "exam.lua")
    with pymupdf.open() as pdf:
        pdf.new_page()
        pdf_bytes = pdf.tobytes()

    def runner(command, **kwargs):
        if command[0] == "pandoc":
            return subprocess.run(command, **kwargs)
        tex = Path(command[-1])
        assert "figure_files/image-1.pdf" in tex.read_text()
        assert (tex.parent / "figure_files/image-1.pdf").read_bytes().startswith(b"%PDF")
        tex.with_suffix(".pdf").write_bytes(pdf_bytes)
        return subprocess.CompletedProcess(command, 0, stdout="")

    service = BuildService(tmp_path, runner)
    service.build_document(source)
    assert (service.build_dir(source) / "figure_files/image-1.pdf").is_file()


def test_pdf_comparison_distinguishes_text_from_layout(tmp_path):
    files = [tmp_path / "reference.pdf", tmp_path / "candidate.pdf"]
    for path, y in zip(files, (40, 80)):
        with pymupdf.open() as pdf:
            page = pdf.new_page()
            page.insert_text((40, y), "Gleicher Inhalt")
            pdf.save(path)

    report = compare_pdf_layout(*files)
    assert report["page_count"] == [1, 1]
    assert report["pages"][0]["text_equal"]
    assert not report["pages"][0]["raster_equal"]
