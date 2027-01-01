from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from material_core.designs import DESIGNS, template_slide_design
from material_core.metadata import read_metadata, set_template
from material_ui import app as material_app
from material_ui.slides import SlidesService
from test_material_ui import material_root, staged_pdf, write_pdf


@pytest.mark.parametrize('design', DESIGNS, ids=lambda design: design['id'])
def test_template_controls_slide_design(tmp_path, design):
    from excalideck.outline import parse_outline

    text = set_template('---\ntitle: Test\ndeck-design: retro\n---\n\n## Einstieg\n\nEine Idee\n',
                        f'src/support/templates/slide-{design["id"]}.typst', 'typst')
    assert read_metadata(text)['deck-design'] == design['id']
    assert template_slide_design(text) == (True, design)
    # Direct header edits cannot leave the deck on the wrong design.
    source = tmp_path / 'slide.qmd'
    source.write_text(text.replace(f'deck-design: {design["id"]}', 'deck-design: foerdermaterial'))
    assert parse_outline(source).design_id == design['id']
    plain = set_template(text, 'src/support/templates/exam-template.typst', 'typst')
    assert template_slide_design(plain) == (False, None)
    assert 'deck-design' not in read_metadata(plain)


def test_slides_require_template_even_when_old_deck_exists(material_root):
    source = material_root / 'notiz.md'
    source.write_text('---\ndeck-design: retro\n---\n\n## Folie\n')
    service = SlidesService(material_app.current_runtime().config)
    deck = service.deck_path(source)
    deck.parent.mkdir(parents=True, exist_ok=True)
    deck.write_text('Alte Folien')
    client = material_app.create_app().test_client()
    assert not client.get('/api/document?path=notiz.md').json['hasSlides']
    assert client.post('/api/slides/ensure', json={'path': 'notiz.md'}).status_code == 400
    assert client.post('/api/slides/rebuild', json={'path': 'notiz.md'}).status_code == 400
    assert deck.read_text() == 'Alte Folien'


@pytest.mark.parametrize('extension', ['qmd', 'md'])
def test_render_rebuilds_matching_slides_and_preserves_backup(material_root, monkeypatch, extension):
    import material_ui.slides as slides_module

    monkeypatch.delenv('MATERIAL_RENDERER', raising=False)
    source = material_root / f'folie.{extension}'
    source.write_text(set_template('## Einstieg\n\nFrage\n', 'src/support/templates/worksheet-retro.typst', 'typst'))
    runtime = material_app.current_runtime()
    renderer = runtime.services.render
    deck = runtime.services.slides.deck_path(source)
    deck.parent.mkdir(parents=True, exist_ok=True)
    deck.write_text('Altes Deck mit Anmerkungen')
    calls = []

    def generate(source, output_path):
        calls.append(source)
        output_path.write_text('Neue Folien')

    def render(command, **kwargs):
        write_pdf(staged_pdf(command))
        return subprocess.CompletedProcess(command, 0, stdout='PDF fertig')

    monkeypatch.setattr(slides_module, 'generate_deck', generate)
    monkeypatch.setattr(renderer.builds, 'run_process', render)
    monkeypatch.setattr(renderer.builds, 'build_tikz_assets', lambda directory: None)
    renderer.worker(source)
    assert renderer.state_payload()['ok'] is True
    assert deck.read_text() == 'Neue Folien'
    assert calls == [source]
    assert next(deck.parent.glob(deck.name + '.bak-*')).read_text() == 'Altes Deck mit Anmerkungen'
    assert renderer.state_payload()['pdf'].endswith('.pdf')


def test_failed_slide_render_restores_existing_deck(material_root, monkeypatch):
    import material_ui.slides as slides_module

    source = material_root / 'slide.qmd'
    source.write_text(set_template('## Einstieg\n', 'src/support/templates/slide-template.typst', 'typst'))
    service = material_app.services().slides
    deck = service.deck_path(source)
    deck.parent.mkdir(parents=True, exist_ok=True)
    deck.write_text('Anmerkungen')

    def fail(*args, **kwargs):
        raise ValueError('Modell nicht darstellbar')

    monkeypatch.setattr(slides_module, 'generate_deck', fail)
    with pytest.raises(ValueError, match='Modell nicht darstellbar'):
        service.rebuild(source)
    assert deck.read_text() == 'Anmerkungen'


@pytest.mark.parametrize('template, succeeds', [('worksheet-retro.typst', True), ('slide-retro.typst', False)])
@pytest.mark.parametrize('failure', ['structure', 'dependency'])
def test_pdf_survives_optional_worksheet_deck_failure(material_root, monkeypatch, template, succeeds, failure):
    from excalideck.generator import DeckDependencyError
    from excalideck.outline import parse_outline

    monkeypatch.delenv('MATERIAL_RENDERER', raising=False)
    source = material_root / 'blatt.qmd'
    source.write_text(set_template(
        '## Aufgaben\n\n:::: {.columns}\n::: {.column}\n## Ziffernkarten\n\nText\n:::\n::::\n',
        f'src/support/templates/{template}', 'typst'))
    runtime = material_app.current_runtime()
    renderer = runtime.services.render

    def render(command, **kwargs):
        write_pdf(staged_pdf(command))
        return subprocess.CompletedProcess(command, 0, stdout='PDF fertig')

    def rebuild(path):
        if failure == 'dependency':
            raise DeckDependencyError('Excaligen fehlt.')
        parse_outline(path)
        pytest.fail('Die verschachtelte Überschrift muss der Folienparser ablehnen.')

    monkeypatch.setattr(renderer.builds, 'run_process', render)
    monkeypatch.setattr(renderer.builds, 'build_tikz_assets', lambda directory: None)
    monkeypatch.setattr(runtime.services.slides, 'rebuild', rebuild)
    renderer.worker(source)
    state = renderer.state_payload()
    reason = 'Excaligen fehlt' if failure == 'dependency' else 'Nicht abgeschlossene Spalten'
    assert state['ok'] is succeeds
    if succeeds:
        assert state['pdf'].endswith('.pdf')
        assert 'zusätzliche Folien konnten nicht erzeugt werden' in state['message']
        assert any(reason in warning for warning in state['detail']['warnings'])
    else:
        assert reason in state['message']


def test_render_plain_pdf_does_not_create_slides(material_root, monkeypatch):
    import material_ui.slides as slides_module

    monkeypatch.delenv('MATERIAL_RENDERER', raising=False)
    source = material_root / 'blatt.qmd'
    source.write_text('---\nformat: pdf\ndeck-design: retro\n---\n\n## Einstieg\n')
    renderer = material_app.services().render

    def render(command, **kwargs):
        write_pdf(staged_pdf(command))
        return subprocess.CompletedProcess(command, 0, stdout='PDF fertig')

    def unexpected(*args, **kwargs):
        pytest.fail('Ein Dokument ohne Folien-Template darf kein Deck erzeugen.')

    monkeypatch.setattr(slides_module, 'generate_deck', unexpected)
    monkeypatch.setattr(renderer.builds, 'run_process', render)
    monkeypatch.setattr(renderer.builds, 'build_tikz_assets', lambda directory: None)
    renderer.worker(source)
    assert renderer.state_payload()['ok'] is True
    assert not material_app.services().slides.deck_path(source).exists()


def test_ensure_updates_design_and_keeps_unchanged_annotated_deck(material_root):
    from material_ui.slides import annotations_path

    source = material_root / 'slide.qmd'
    source.write_text(set_template('## Einstieg\n\nFrage\n', 'src/support/templates/slide-retro.typst', 'typst'))
    service = material_app.services().slides
    deck, generated = service.ensure(source)
    assert generated
    old = deck.read_bytes()
    sidecar = annotations_path(deck)
    sidecar.parent.mkdir(parents=True, exist_ok=True)
    sidecar.write_text('{"elements": [{"id": "alter-strich"}], "files": {}}')
    assert service.ensure(source) == (deck, False)
    assert deck.read_bytes() == old
    source.write_text(set_template(source.read_text(), 'src/support/templates/slide-foerdermaterial.typst', 'typst'))
    assert service.ensure(source) == (deck, True)
    assert deck.read_bytes() != old
    backup = next(deck.parent.glob(deck.name + '.bak-*'))
    assert backup.read_bytes() == old
    assert annotations_path(backup).read_text() == '{"elements": [{"id": "alter-strich"}], "files": {}}'
    # Anmerkungen ohne Folienbezug ueberleben den Rebuild unabhaengig vom Design.
    assert sidecar.read_text() == '{"elements": [{"id": "alter-strich"}], "files": {}}'
    assert service.ensure(source) == (deck, False)


def test_rebuild_publishes_only_after_generation_and_restores_annotations_on_failure(material_root, monkeypatch):
    import material_ui.slides as module

    source = material_root / 'slide.qmd'
    source.write_text(set_template('## Einstieg\n', 'src/support/templates/slide-template.typst', 'typst'))
    service = material_app.services().slides
    deck, _ = service.ensure(source)
    original = deck.read_bytes()
    sidecar = module.annotations_path(deck)
    sidecar.parent.mkdir(parents=True, exist_ok=True)
    sidecar.write_text('Anmerkungen')
    stamp = service.source_stamp(deck).read_bytes()

    def generate(source, output_path):
        assert deck.read_bytes() == original
        assert sidecar.read_text() == 'Anmerkungen'
        output_path.write_text('Neues Deck')

    write = module.atomic_write_text

    def fail_stamp(path, text):
        if path == service.source_stamp(deck):
            raise OSError('Speicher voll')
        write(path, text)

    monkeypatch.setattr(module, 'generate_deck', generate)
    monkeypatch.setattr(module, 'atomic_write_text', fail_stamp)
    with pytest.raises(OSError, match='Speicher voll'):
        service.rebuild(source)
    assert deck.read_bytes() == original
    assert sidecar.read_text() == 'Anmerkungen'
    assert service.source_stamp(deck).read_bytes() == stamp


def test_browser_reports_outdated_api_instead_of_hiding_slides_silently(material_root):
    from test_material_ui import LiveServer, free_port, sync_playwright

    if sync_playwright is None:
        pytest.skip('Playwright ist nicht installiert')
    source = material_root / 'slide.qmd'
    source.write_text(set_template('## Einstieg\n', 'src/support/templates/slide-foerdermaterial.typst', 'typst'))
    with LiveServer(material_app.create_app(), free_port()) as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page()
        page.add_init_script('localStorage.setItem("material-ui:auto-render", "false")')

        def old_api(route):
            response = route.fetch()
            data = response.json()
            data.pop('hasSlides', None)
            route.fulfill(response=response, json=data)

        page.route('**/api/document?**', old_api)
        page.goto(url, wait_until='networkidle')
        warning = page.get_by_text('Der Material-UI-Server ist veraltet', exact=False)
        warning.wait_for(state='visible')
        assert 'Server neu starten' in warning.inner_text()
        page.locator('#headerMenuToggle').click()
        assert page.locator('#restartServer').is_visible()
        browser.close()


def test_rebuilt_deck_carries_bound_annotations_onto_matching_slides(material_root):
    import json
    from material_ui.slides import annotations_path

    source = material_root / 'slide.qmd'
    source.write_text(set_template('## Einstieg\n\nFrage\n', 'src/support/templates/slide-template.typst', 'typst'))
    slides = material_app.services().slides
    deck, _ = slides.ensure(source)
    path = deck.relative_to(material_root).as_posix()
    client = material_app.create_app().test_client()
    old_revision = client.get('/api/deck', query_string={'path': path}).headers['X-Material-Revision']
    old_frame = next(element['id'] for element in json.loads(deck.read_text(encoding='utf-8'))['elements']
                     if element.get('type') == 'frame')
    # Nur den Folientext ändern, Titel und Position bleiben: der typische
    # Rebuild waehrend des Unterrichts.
    source.write_text(source.read_text().replace('Frage', 'Neue Frage'))
    slides.rebuild(source)
    new_frame = next(element['id'] for element in json.loads(deck.read_text(encoding='utf-8'))['elements']
                     if element.get('type') == 'frame')
    assert new_frame != old_frame
    bound = json.dumps({'elements': [
        {'id': 'folien-notiz', 'type': 'freedraw', 'frameId': old_frame,
         'customData': {'presenterAnnotation': True, 'annotationSlide': old_frame}}], 'files': {}})
    response = client.post('/api/deck/annotations/save', json={
        'path': path, 'scene': bound, 'revision': None, 'deckRevision': old_revision,
    })
    assert response.status_code == 200
    carried = json.loads(annotations_path(deck).read_text(encoding='utf-8'))['elements']
    assert carried[0]['frameId'] == new_frame
    assert carried[0]['customData']['annotationSlide'] == new_frame


def test_slide_rebuild_transfers_saved_annotations_to_matching_frames(material_root):
    import json
    from material_ui.slides import annotations_path

    source = material_root / 'slide.qmd'
    source.write_text(set_template('## Einstieg\n\nFrage\n', 'src/support/templates/slide-template.typst', 'typst'))
    slides = material_app.services().slides
    deck, _ = slides.ensure(source)
    old_scene = json.loads(deck.read_text(encoding='utf-8'))
    old_frame = next(element['id'] for element in old_scene['elements'] if element.get('type') == 'frame')
    # Gespeicherte Anmerkungen: eine auf der Folie, eine auf einer verschollenen
    # Folie, eine ohne Folienbezug.
    sidecar = annotations_path(deck)
    sidecar.parent.mkdir(parents=True, exist_ok=True)
    sidecar.write_text(json.dumps({'type': 'excalidraw', 'elements': [
        {'id': 'folien-notiz', 'type': 'freedraw', 'frameId': old_frame,
         'customData': {'presenterAnnotation': True, 'annotationSlide': old_frame}},
        {'id': 'verwaiste-notiz', 'type': 'freedraw', 'frameId': 'verschwundene-folie',
         'customData': {'presenterAnnotation': True, 'annotationSlide': 'verschwundene-folie'}},
        {'id': 'lose-notiz', 'type': 'freedraw', 'frameId': None,
         'customData': {'presenterAnnotation': True}},
    ], 'files': {}}))
    source.write_text(source.read_text().replace('Frage', 'Neue Frage'))
    _, _, warning = slides.rebuild(source)
    # Der Hinweis nennt die Anmerkung, die keine Folie mehr hat, statt sie still
    # zu verwerfen; die Fassung davor liegt in der Rebuild-Sicherung.
    assert '1 Anmerkung ohne passende Folie wurde nicht übertragen' in warning
    new_scene = json.loads(deck.read_text(encoding='utf-8'))
    new_frame = next(element['id'] for element in new_scene['elements'] if element.get('type') == 'frame')
    backup = next(deck.parent.glob(deck.name + '.bak-*'))
    archived = json.loads(annotations_path(backup).read_text(encoding='utf-8'))
    assert len(archived['elements']) == 3
    # Die Rebuild-Sicherung behaelt alles; das Sidecar traegt die Folien-Anmerkung
    # auf der neuen Frame-ID weiter, die verwaiste entfaellt, die lose bleibt.
    carried = json.loads(sidecar.read_text(encoding='utf-8'))['elements']
    assert carried == [
        {'id': 'folien-notiz', 'type': 'freedraw', 'frameId': new_frame,
         'customData': {'presenterAnnotation': True, 'annotationSlide': new_frame}},
        {'id': 'lose-notiz', 'type': 'freedraw', 'frameId': None,
         'customData': {'presenterAnnotation': True}},
    ]


def test_rebuilt_deck_carries_annotations_and_rejects_renamed_slides(material_root):
    import json
    from material_ui.slides import annotations_path

    source = material_root / 'slide.qmd'
    source.write_text(set_template('## Alte Folie\n\nText\n', 'src/support/templates/slide-template.typst', 'typst'))
    slides = material_app.services().slides
    deck, _ = slides.ensure(source)
    path = deck.relative_to(material_root).as_posix()
    client = material_app.create_app().test_client()
    old_revision = client.get('/api/deck', query_string={'path': path}).headers['X-Material-Revision']
    source.write_text(source.read_text().replace('Alte Folie', 'Neue Folie'))
    slides.rebuild(source)
    backup = next(deck.parent.glob(deck.name + '.bak-*'))
    old_frame = next(element['id'] for element in json.loads(backup.read_text(encoding='utf-8'))['elements']
                     if element.get('type') == 'frame')
    revision = client.get('/api/deck', query_string={'path': path}).headers['X-Material-Revision']
    assert revision != old_revision
    loose = json.dumps({'elements': [{'id': 'freie-notiz', 'type': 'freedraw'}], 'files': {}})
    bound = json.dumps({'elements': [
        {'id': 'folien-notiz', 'type': 'freedraw', 'frameId': old_frame,
         'customData': {'presenterAnnotation': True, 'annotationSlide': old_frame}}], 'files': {}})
    # Umbenannte Folie: Lose Anmerkungen wandern auf die neue Fassung und der
    # Client erhaelt die aktuelle Deck-Revision zurueck.
    carried_save = client.post('/api/deck/annotations/save', json={
        'path': path, 'scene': loose, 'revision': None, 'deckRevision': old_revision,
    })
    assert carried_save.status_code == 200
    assert carried_save.json['deckRevision'] == revision
    carried = json.loads(annotations_path(deck).read_text(encoding='utf-8'))['elements']
    assert carried == [{'id': 'freie-notiz', 'type': 'freedraw'}]
    sidecar_revision = client.get('/api/deck/annotations', query_string={'path': path}).headers['X-Material-Revision']
    # Anmerkungen auf der umbenannten Folie bleiben bewusst abgewiesen.
    conflict = client.post('/api/deck/annotations/save', json={
        'path': path, 'scene': bound, 'revision': sidecar_revision, 'deckRevision': old_revision,
    })
    assert conflict.status_code == 409
    assert conflict.json['error']['code'] == 'deck_changed'
    # Alte Clients ohne Deck-Revision dürfen den Schutz nicht umgehen.
    assert client.post('/api/deck/annotations/save', json={
        'path': path, 'scene': bound, 'revision': None,
    }).status_code == 409
    # Gegenwärtige Deck-Revision speichert wie zuvor ohne Abgleich.
    assert client.post('/api/deck/annotations/save', json={
        'path': path, 'scene': bound, 'revision': sidecar_revision, 'deckRevision': revision,
    }).status_code == 200


@pytest.mark.parametrize('nested', [False, True])
def test_ensure_rebuilds_when_embedded_image_changes(material_root, nested):
    source = material_root / 'slide.qmd'
    asset = material_root / 'bild.svg'
    asset.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100"><rect width="100" height="100" fill="red"/></svg>')
    image = '![](bild.svg)\n'
    if nested:
        image = '::: {.columns}\n::: {.column}\n[Infobox]\n\n' + image + '\n[/Infobox]\n:::\n::: {.column}\nText\n:::\n:::\n'
    source.write_text(set_template('## Bild\n\n' + image, 'src/support/templates/slide-template.typst', 'typst'))
    slides = material_app.services().slides
    deck, _ = slides.ensure(source)
    original = deck.read_bytes()
    assert slides.ensure(source) == (deck, False)
    # Auch gleicher Dateiname, gleiche Länge und gleiche mtime müssen erkannt werden.
    import os
    stamp = asset.stat()
    asset.write_text(asset.read_text().replace('red', 'tan'))
    os.utime(asset, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert slides.ensure(source) == (deck, True)
    assert deck.read_bytes() != original
    assert slides.ensure(source) == (deck, False)


def test_slide_rebuild_keeps_annotations_when_they_cannot_be_rewritten(material_root, monkeypatch):
    import json
    import material_ui.slides as module

    source = material_root / 'slide.qmd'
    source.write_text(set_template('## Einstieg\n\nFrage\n', 'src/support/templates/slide-template.typst', 'typst'))
    slides = material_app.services().slides
    deck, _ = slides.ensure(source)
    old_frame = next(element['id'] for element in json.loads(deck.read_text(encoding='utf-8'))['elements']
                     if element.get('type') == 'frame')
    sidecar = module.annotations_path(deck)
    sidecar.parent.mkdir(parents=True, exist_ok=True)
    sidecar.write_text(json.dumps({'type': 'excalidraw', 'elements': [
        {'id': 'folien-notiz', 'type': 'freedraw', 'frameId': old_frame,
         'customData': {'presenterAnnotation': True, 'annotationSlide': old_frame}}], 'files': {}}), encoding='utf-8')
    before = sidecar.read_text(encoding='utf-8')
    write = module.atomic_write_text

    def fail_sidecar(path, text=None, **kwargs):
        if path == sidecar:
            raise OSError('Speicher voll')
        return write(path, text, **kwargs)

    monkeypatch.setattr(module, 'atomic_write_text', fail_sidecar)
    source.write_text(source.read_text(encoding='utf-8').replace('Frage', 'Neue Frage'))
    identifier = slides.start(source)
    runtime = material_app.current_runtime()
    with runtime.worker_lock:
        workers = list(runtime.workers)
    for worker in workers:
        worker.join(5)
    record = slides.queue.jobs.get(identifier)
    # Der Folienbau gelingt; die Anmerkungen bleiben liegen, statt bei einer
    # Stoerung stillschweigend entfernt zu werden, und der Hinweis erreicht die
    # Oberflaeche als Teil des Auftragsergebnisses.
    assert record['ok'] is True
    assert 'unverändert erhalten' in record['annotation_warning']
    assert next(deck.parent.glob(deck.name + '.bak-*')).is_file()
    assert sidecar.read_text(encoding='utf-8') == before


def test_slide_rebuild_keeps_only_recent_backups(material_root, monkeypatch):
    import material_ui.slides as module

    source = material_root / 'slide.qmd'
    source.write_text(set_template('## Einstieg\n', 'src/support/templates/slide-template.typst', 'typst'))
    slides = material_app.services().slides
    deck, _ = slides.ensure(source)
    runs = []

    def generate(source, output_path):
        runs.append(True)
        output_path.write_text(f'Deck {len(runs)}')

    monkeypatch.setattr(module, 'generate_deck', generate)
    for _ in range(module.BACKUP_LIMIT + 3):
        slides.rebuild(source)
    backups = sorted(deck.parent.glob(f'{deck.name}.bak-*'))
    # Aeltere Sicherungen wuerden den Build-Ordner samt Bildern unbegrenzt wachsen
    # lassen; die juengste bleibt als Rueckfall erhalten.
    assert len(backups) == module.BACKUP_LIMIT
    assert backups[-1].read_text() == f'Deck {len(runs) - 1}'


def test_slides_endpoint_reports_full_queue_as_conflict(material_root):
    source = material_root / 'slide.qmd'
    source.write_text(set_template('## Einstieg\n', 'src/support/templates/slide-template.typst', 'typst'))
    app = material_app.create_app()
    app.testing = True
    runtime = app.extensions['material_runtime']
    runtime.services.slides.queue.limit = 0
    try:
        response = app.test_client().post('/api/slides/ensure', json={'path': 'slide.qmd'})
    finally:
        runtime.close()
    # Eine volle Warteschlange ist ein Konflikt, keine Fehleingabe.
    assert response.status_code == 409
    assert response.json['error']['code'] == 'conflict'
    assert 'Auftragswarteschlange ist voll' in response.json['error']['message']


def test_slide_author_id_stays_out_of_the_heading(material_root):
    from excalideck.outline import parse_outline

    source = material_root / 'slide.qmd'
    source.write_text(set_template('## Einstieg {#einstieg}\n\nFrage\n', 'src/support/templates/slide-template.typst', 'typst'))
    slide = parse_outline(source).slides[0]
    # Die Kennung gehoert zur Folie, nicht in die Ueberschrift.
    assert slide.title == 'Einstieg'
    assert slide.slide_id == 'einstieg'


def test_slide_rebuild_keeps_annotations_when_the_heading_is_renamed(material_root):
    import json
    from material_ui.slides import annotations_path

    source = material_root / 'slide.qmd'
    source.write_text(set_template('## Einstieg {#einstieg}\n\nFrage\n', 'src/support/templates/slide-template.typst', 'typst'))
    slides = material_app.services().slides
    deck, _ = slides.ensure(source)
    old_frame = next(element['id'] for element in json.loads(deck.read_text(encoding='utf-8'))['elements']
                     if element.get('type') == 'frame')
    sidecar = annotations_path(deck)
    sidecar.parent.mkdir(parents=True, exist_ok=True)
    sidecar.write_text(json.dumps({'type': 'excalidraw', 'elements': [
        {'id': 'folien-notiz', 'type': 'freedraw', 'frameId': old_frame,
         'customData': {'presenterAnnotation': True, 'annotationSlide': old_frame}}], 'files': {}}), encoding='utf-8')
    # Titel korrigieren, Kennung behalten: die Anmerkungen der Stunde bleiben.
    source.write_text(source.read_text(encoding='utf-8').replace('## Einstieg {#einstieg}', '## Ein neuer Einstieg {#einstieg}'))
    _, _, warning = slides.rebuild(source)
    assert warning is None
    new_frame = next(element['id'] for element in json.loads(deck.read_text(encoding='utf-8'))['elements']
                     if element.get('type') == 'frame')
    assert new_frame != old_frame
    carried = json.loads(sidecar.read_text(encoding='utf-8'))['elements']
    assert carried[0]['frameId'] == new_frame
    assert carried[0]['customData']['annotationSlide'] == new_frame


def test_slide_rebuild_follows_slides_when_the_order_changes(material_root):
    import json
    from material_ui.slides import annotations_path

    source = material_root / 'slide.qmd'
    body = '## Erste {#erste}\n\nA\n\n## Zweite {#zweite}\n\nB\n'
    source.write_text(set_template(body, 'src/support/templates/slide-template.typst', 'typst'))
    slides = material_app.services().slides
    deck, _ = slides.ensure(source)
    erste = next(element['id'] for element in json.loads(deck.read_text(encoding='utf-8'))['elements']
                 if element.get('type') == 'frame' and element.get('name') == 'Erste')
    sidecar = annotations_path(deck)
    sidecar.parent.mkdir(parents=True, exist_ok=True)
    sidecar.write_text(json.dumps({'type': 'excalidraw', 'elements': [
        {'id': 'folien-notiz', 'type': 'freedraw', 'frameId': erste,
         'customData': {'presenterAnnotation': True, 'annotationSlide': erste}}], 'files': {}}), encoding='utf-8')
    # Folien tauschen die Plaetze: Die Anmerkung gehoert weiterhin zu "Erste",
    # obwohl deren Rechteck jetzt an anderer Stelle liegt.
    source.write_text(source.read_text(encoding='utf-8').replace(
        body, '## Zweite {#zweite}\n\nB\n\n## Erste {#erste}\n\nA\n'))
    _, _, warning = slides.rebuild(source)
    assert warning is None
    moved = next(element['id'] for element in json.loads(deck.read_text(encoding='utf-8'))['elements']
                 if element.get('type') == 'frame' and element.get('name') == 'Erste')
    carried = json.loads(sidecar.read_text(encoding='utf-8'))['elements']
    assert carried[0]['frameId'] == moved
    assert moved != erste


def test_frame_mapping_pairs_older_decks_by_geometry():
    from material_ui.slides import frame_mapping

    def scene(frame_id, name, x=0):
        return {'elements': [{'id': frame_id, 'type': 'frame', 'name': name,
                              'x': x, 'y': 0, 'width': 1600, 'height': 900}]}

    # Decks ohne Folienkennung: gleiche Lage und gleicher Titel passen zusammen.
    assert frame_mapping(scene('alt', 'Einstieg'), scene('neu', 'Einstieg')) == {'alt': 'neu'}
    # Alles andere bleibt ohne Zuordnung, damit nichts auf die falsche Folie wandert.
    assert frame_mapping(scene('alt', 'Einstieg'), scene('neu', 'Ausstieg')) == {}
    assert frame_mapping(scene('alt', 'Einstieg'), scene('neu', 'Einstieg', x=2000)) == {}


def test_two_deck_locks_do_not_deadlock_in_opposite_order(tmp_path):
    import threading
    import time
    from material_ui.slides import deck_locks

    first, second = tmp_path / 'erstes.excalidraw', tmp_path / 'zweites.excalidraw'
    barrier = threading.Barrier(2)

    def work(pair):
        barrier.wait(5)
        with deck_locks(*pair):
            # Ohne feste Reihenfolge warten beide Laeufe hier aufeinander.
            time.sleep(0.05)

    threads = [threading.Thread(target=work, args=(pair,))
               for pair in ((first, second), (second, first))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert not any(thread.is_alive() for thread in threads)


def test_deck_lock_entries_do_not_accumulate(tmp_path):
    import gc
    from material_ui import slides as module

    deck = tmp_path / 'deck.excalidraw'

    def use():
        lock = module.deck_lock(deck)
        with lock:
            pass
        del lock

    use()
    gc.collect()
    # Der Eintrag gehoert zum laufenden Zugriff, nicht fuer immer zum Pfad.
    assert deck.resolve() not in module._LOCKS


@pytest.mark.parametrize(("filename", "template"), [
    ("01 slide.qmd", ""),
    ("vortrag.qmd", "slide-unregistered.typst"),
])
def test_presentation_without_registered_design_opens_standard_deck(material_root, filename, template):
    from excalideck.outline import parse_outline

    source = material_root / filename
    text = f"---\ntitle: Test\ntemplate: {template}\ndeck-design: unknown\n---\n\n## Einstieg\n\nHallo\n"
    source.write_text(text)
    client = material_app.create_app().test_client()
    doc = client.get("/api/document", query_string={"path": filename}).get_json()
    assert doc["isPresentation"] and doc["hasSlides"]
    preview = client.post("/api/document/metadata", json={"path": filename, "text": text}).get_json()
    assert preview["isPresentation"] and preview["hasSlides"]
    assert parse_outline(source).design_id is None
    service = SlidesService(material_app.current_runtime().config)
    assert service.ensure(source)[0].is_file()
    assert service.is_current(source)
    assert source.read_text() == text
    assert template_slide_design("---\ntemplate: exam-template.typst\n---\n", source) == (False, None)


def test_annotations_move_with_their_slide_and_extra_slides_survive():
    from material_ui.slides import frame_mapping, mapped_annotations

    def scene(ident, x):
        return {'elements': [{'id': ident, 'type': 'frame', 'x': x, 'y': 0, 'width': 1600, 'height': 900,
                              'customData': {'slideKey': 'aufgabe'}}]}

    stroke = {'id': 's', 'type': 'freedraw', 'x': 300, 'y': 400, 'frameId': 'alt',
              'customData': {'annotationSlide': 'alt'}}
    extra = {'id': 'extra', 'type': 'frame', 'x': 0, 'y': 1200, 'customData': {'insertAfter': 'alt'}}
    on_extra = {'id': 't', 'type': 'freedraw', 'x': 100, 'y': 1300, 'frameId': 'extra',
                'customData': {'annotationSlide': 'extra'}}
    mapped = mapped_annotations([stroke, on_extra, extra], frame_mapping(scene('alt', 0), scene('neu', 1680)))
    assert (mapped[0]['x'], mapped[0]['y'], mapped[0]['frameId']) == (1980, 400, 'neu')
    assert mapped[1] == on_extra
    assert (mapped[2]['customData']['insertAfter'], mapped[2]['y']) == ('neu', 1200)
