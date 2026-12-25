import json
import shutil
import subprocess

import pymupdf
import pytest

from material_core.builds import BuildService
from material_core.layout import check_layout
from material_core.variants import division_tasks, previews
from test_template_versions import versions
from test_material_ui_search_index import application, write_source

SAMPLE = """---
title: Teilbarkeit
teilbarkeit: {version: 1, startwert: 42, anzahl: 3, bis: 60, stufe: 1}
format:
  typst:
    template: src/support/templates/worksheet-test.typst
---

:::: {#eins .variantenaufgabe}
Ist 36 durch 4 teilbar?

::: {.musterantwort}
Antwortcode Ja, neunmal.
:::
::::

::: {.hilfe variante="basis"}
Hilfebeispiel
:::

::: {#zwei .teilbarkeit}
:::

:::: {#drei .variantenaufgabe variante="erweiterung"}
Begründungsauftrag

::: {.musterantwort}
Zusatzantwort
:::
::::
"""


def test_division_tasks():
    for seed in range(100):
        options = dict(version=1, startwert=seed, anzahl=12, stufe=seed % 2 + 1)
        tasks = division_tasks(options)
        assert tasks == division_tasks(options)
        assert len({(n, d) for n, d, _, _ in tasks}) == 12
        for n, d, q, r in tasks:
            assert 2 <= d < n <= 60 and d * q + r == n and 0 <= r < d
    for invalid in [dict(version=2), dict(bis=10, anzahl=50), dict(stufe=3), dict(startwert=True)]:
        with pytest.raises(ValueError):
            division_tasks(options | invalid)


@pytest.mark.skipif(not shutil.which("typst") or not shutil.which("pandoc"), reason="Typst/Pandoc fehlt")
def test_six_previews(versions):
    source = versions.root / "ab_test.qmd"
    source.write_text(SAMPLE)
    builds = BuildService(versions.root, subprocess.run)
    pdf = builds.build_document(source).pdf_path
    original = pdf.read_bytes()
    with pymupdf.open(pdf) as doc:
        assert "Antwortcode" not in doc[0].get_text()
    artifacts = {p: (p.stat().st_mtime_ns, p.read_bytes())
                 for p in builds.build_dir(source).glob("ab_test.*") if p.is_file()}
    assert any(p.name.endswith(".material-ui.json") for p in artifacts)
    files = previews(builds, source, SAMPLE, versions.root / "build/varianten")
    assert all((p.stat().st_mtime_ns, p.read_bytes()) == state for p, state in artifacts.items())
    assert len({p.parent for p in files}) == 6
    for path in files:
        with pymupdf.open(path) as doc:
            text = " ".join(page.get_text() for page in doc)
        assert ("Hilfebeispiel" in text) == path.name.startswith("basis")
        assert ("Begründungsauftrag" in text) == path.name.startswith("erweiterung")
        assert ("Antwortcode" in text) == ("loesung" in path.name)
        assert ("Zusatzantwort" in text) == (path.name == "erweiterung-loesung.pdf")
        assert text.count("teilbar?") == 4
        assert "[Schreiblinien" not in text and "[Abstand" not in text
    assert pdf.read_bytes() == original and source.read_text() == SAMPLE


def test_last_page(tmp_path):
    with pymupdf.open() as doc:
        for i in [1, 2]:
            page = doc.new_page()
            page.insert_text((40, 808), f"Seite {i}")
            if i == 1:
                page.insert_text((40, 200), "Aufgabe")
        doc.save(tmp_path / "empty.pdf")
        page.draw_line((50, 150), (350, 150))
        doc.save(tmp_path / "lines.pdf")
    assert any(i["code"] == "empty-last-page" and i["page"] == 2 for i in check_layout(tmp_path / "empty.pdf"))
    assert not check_layout(tmp_path / "lines.pdf")


def test_search_usage_paging_and_skills(application, tmp_path):
    folder = 'unterricht/mathe/klasse-05/einheit'
    for i in range(100):
        write_source(tmp_path, f'{folder}/ab_{i:03}.qmd', header="title: Test" + ("\nkompetenzen: [D1]" if i == 80 else ""))
    data = dict(titel='Test', thema='Mathe', kurzbeschreibung='', kompetenzen=['U1'],
                einsatz=[dict(datum='2025-01-05', material='ab_080.qmd', status='verwendet')])
    manifest = tmp_path / folder / 'einheit.yaml'
    manifest.write_text(json.dumps(data))
    client = application.test_client()
    a = client.get('/api/search?q=wurzel').json
    b = client.get('/api/search?q=wurzel&offset=50').json
    assert a['hasMore'] and not b['hasMore']
    assert len({r['path'] for r in a['results'] + b['results']}) == 100
    def results():
        return client.get('/api/search?usage=verwendet&competence=D1').json['results']
    hit, = results()
    assert hit['path'].endswith('ab_080.qmd') and hit['skills'] == ['D1'] and hit['unitSkills'] == ['U1']
    data['einsatz'][0]['status'] = 'geplant'
    manifest.write_text(json.dumps(data))
    assert results() == []


def test_group_notes_revision_and_offline(application, tmp_path, monkeypatch):
    from io import BytesIO
    from zipfile import ZipFile

    folder = 'unterricht/mathe/klasse-05/einheit'
    source = write_source(tmp_path, f'{folder}/ab_a.qmd', header="title: Eins\nonline: true\nlizenz: eigen")
    solution = write_source(tmp_path, f'{folder}/ab_a-loesung.qmd', header="title: Antwort\nkind: Lösung")
    data = dict(titel='Thema', thema='Mathe', kurzbeschreibung='', arbeitsblaetter_fertig={source.name: True},
                einsatz=[dict(datum='2025-01-05', lerngruppe=g, material=source.name, status='verwendet',
                              notiz='Privat ' + g) for g in 'AB'])
    (source.parent / 'einheit.yaml').write_text(json.dumps(data))
    client = application.test_client()
    def unit():
        return next(v for v in client.get('/api/units').json['units'] if v['path'] == folder)
    before = unit()
    change = dict(path=folder, revision=before['revision'], material=source.name, dates=['2025-01-05'],
                  lerngruppe='A', notiz='Neu', ueberarbeiten=True)
    assert client.post('/api/units/dates', json=change).status_code == 200
    assert client.post('/api/units/dates', json=change).status_code == 409
    current = unit()
    assert [use['notiz'] for use in current['data']['einsatz']] == ['Neu', 'Privat B']
    assert current['data']['einsatz'][0]['ueberarbeiten']
    assert client.get('/api/search', query_string={'usage': 'überarbeiten'}).json['results'][0]['path'].endswith(source.name)
    builds = application.extensions['material_runtime'].services.builds
    def pdf(src):
        path = src.with_suffix('.pdf')
        with pymupdf.open() as doc:
            page = doc.new_page()
            page.insert_text((50, 80), "Antwort" if src == solution else "Blatt")
            doc.set_metadata({'author': 'Privat B'})
            page.insert_link({'kind': pymupdf.LINK_URI, 'from': pymupdf.Rect(10, 10, 25, 25),
                              'uri': 'https://example.invalid/?code=privat'})
            doc.save(path)
        return path
    monkeypatch.setattr(builds, 'find_pdf', pdf)
    monkeypatch.setattr(builds, 'pdf_is_current', lambda src: True)
    def export(names, **kwargs):
        return client.post('/api/units/offline', json=dict(path=folder, revision=current['revision'],
                                                          materials=names) | kwargs)
    assert export([source.name], revision=before['revision']).status_code == 409
    assert export([solution.name]).status_code == 400
    assert export(['../fremd.qmd']).status_code == 400
    for teacher in [False, True]:
        names = [source.name, solution.name] if teacher else [source.name]
        result = export(names, teacher=teacher)
        assert result.status_code == 200, result.json
        with ZipFile(BytesIO(result.data)) as archive:
            assert len(archive.namelist()) == len(names) + 1
            index = archive.read('index.html').decode()
            assert ('Antwort' in index) == teacher
            assert 'Privat' not in index and folder not in index
            for name in archive.namelist():
                if name.endswith('.pdf'):
                    assert f'href="{name}"' in index
                    with pymupdf.open(stream=archive.read(name), filetype='pdf') as doc:
                        assert not doc.metadata['author'] and not doc[0].get_links()
    monkeypatch.setattr(builds, 'pdf_is_current', lambda src: False)
    assert export([source.name]).status_code == 400


def test_browser_search_pages_and_usage(application, tmp_path):
    from test_material_ui import LiveServer, free_port, sync_playwright
    if not sync_playwright:
        pytest.skip("Playwright fehlt")
    folder = 'unterricht/mathe/klasse-05/einheit'
    for i in range(84):
        write_source(tmp_path, f'{folder}/ab_{i:03}.qmd')
    data = dict(titel='Test', thema='Mathe', kurzbeschreibung='', kompetenzen=['U1'],
                einsatz=[dict(datum='2025-01-05', material='ab_080.qmd', status='verwendet')])
    (tmp_path / folder / 'einheit.yaml').write_text(json.dumps(data))
    with LiveServer(application, free_port()) as url, sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(8000)
        page.add_init_script('localStorage.setItem("material-ui:active-view", "folder")')
        page.goto(url, wait_until='networkidle')
        page.locator('#documentSearch').fill("wurzel")
        page.locator('#moreResults').click()
        page.wait_for_function('document.querySelectorAll(".document-option").length === 84')
        page.locator('#usageFilter').select_option('verwendet')
        page.locator('#competenceFilter').fill('U1')
        page.locator('.document-option').filter(has_text='Einheit: U1').wait_for()
        assert page.locator('.document-option').count() == 1
        assert page.locator('.document-option').get_attribute('data-path').endswith('ab_080.qmd')
        assert page.locator('#moreResults').is_hidden()
        browser.close()


def test_linked_material_combines_unit_skills(application, tmp_path):
    parent = 'unterricht/mathe/klasse-05'
    write_source(tmp_path, f'{parent}/a/ab_1.qmd', header='title: Teiler\nkind: Arbeitsblatt')
    for name in ['a', 'b']:
        folder = tmp_path / parent / name
        folder.mkdir(exist_ok=True)
        data = dict(titel=name, thema='Mathe', kurzbeschreibung='', kompetenzen=[name.upper()])
        if name == 'b':
            data['verlinkte_materialien'] = ['../a/ab_1.qmd']
            data['nicht_verwendet'] = ['../a/ab_1.qmd']
        (folder / 'einheit.yaml').write_text(json.dumps(data))
    result = application.test_client().get('/api/search', query_string={'usage': 'nicht verwendet', 'competence': 'B'})
    item, = result.json['results']
    assert item['unitSkills'] == ['A', 'B'] and item['usage'] == ['nicht verwendet']


def test_browser_offline_and_notes(application, tmp_path, monkeypatch):
    from test_material_ui import LiveServer, free_port, sync_playwright
    from zipfile import ZipFile
    if not sync_playwright:
        pytest.skip("Playwright fehlt")
    folder = 'unterricht/mathe/klasse-05/einheit'
    source = write_source(tmp_path, f'{folder}/ab_a.qmd', header="title: ABC\nonline: true\nlizenz: eigen")
    data = dict(titel='Probe', thema='Mathe', kurzbeschreibung='', arbeitsblaetter_fertig={source.name: True},
                einsatz=[dict(datum='2026-11-06', lerngruppe=g, material=source.name, status='verwendet',
                              notiz='Privat ' + g) for g in 'AB'])
    (source.parent / 'einheit.yaml').write_text(json.dumps(data))
    builds = application.extensions['material_runtime'].services.builds
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((50, 80), "Schülerblatt")
        pdf.save(tmp_path / 'blatt.pdf')
    monkeypatch.setattr(builds, 'find_pdf', lambda *args, **kwargs: tmp_path / 'blatt.pdf')
    monkeypatch.setattr(builds, 'pdf_is_current', lambda *args, **kwargs: True)
    with LiveServer(application, free_port()) as url, sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(7000)
        # Nicht auf networkidle warten: Der PDF-Rahmen wird headless abgebrochen und gilt dann nie als fertig.
        page.goto(url, wait_until='domcontentloaded')
        page.locator('#viewButton-units').click()
        card = page.locator(f'[data-unit-path="{folder}"]')
        if card.get_attribute("open") is None:
            card.locator(':scope > summary').click()
        card.locator('.unit-material-use').click()
        dialog = page.locator('dialog[open]')
        dialog.get_by_role('button', name='Privat B').click()
        note = dialog.locator('textarea[name=notiz]')
        assert note.input_value() == 'Privat B'
        note.fill("Neue Notiz")
        dialog.get_by_role('button', name='Einsatz speichern').click()
        dialog.wait_for(state='hidden')
        page.wait_for_function("() => !document.querySelector('dialog[open]')")
        card.get_by_role('button', name='Offline-Paket').click()
        dialog.locator('input[name=materials]').check()
        with page.expect_download() as downloading:
            dialog.get_by_role('button', name='ZIP herunterladen').click()
        with ZipFile(downloading.value.path()) as archive:
            archive.extractall(tmp_path / 'offline')
        page.context.set_offline(True)
        page.goto((tmp_path / 'offline/index.html').as_uri())
        assert page.get_by_role('link', name='ABC').get_attribute('href') == 'material/01.pdf'
        browser.close()
