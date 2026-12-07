"""Regression tests for dialog layout and keyboard accessibility of the UI."""
import pytest

from material_ui.app import create_app
from material_ui.config import AppConfig
from test_material_ui import LiveServer, free_port, sync_playwright, write_qmd


def test_narrow_dialogs_stay_in_viewport_and_scroll(tmp_path):
    if sync_playwright is None:
        pytest.skip('Playwright fehlt')
    write_qmd(tmp_path / 'unterricht' / 'ab.qmd', '---\ntitle: Brüche\n---\n\nText\n')
    app = create_app(config=AppConfig(tmp_path))
    try:
        with LiveServer(app, free_port()) as url, sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            page = browser.new_page(viewport={'width': 800, 'height': 600})
            page.add_init_script('localStorage.setItem("material-ui:auto-render", "false")')
            page.goto(url, wait_until='networkidle')
            from playwright.sync_api import expect
            # Die Ablageflaeche des Bildimports ist ein echter Button (Enter/Space).
            assert page.locator('#drop').evaluate('element => element.tagName') == 'BUTTON'
            page.locator('#newDoc').click()
            panel = page.locator('#newDocModal .modal-panel')
            expect(panel).to_be_visible()
            box = panel.bounding_box()
            assert box['x'] >= 0 and box['x'] + box['width'] <= 800
            assert box['y'] >= 0 and box['y'] + box['height'] <= 600
            # Ein langes Formular darf nicht unter den Viewport fallen.
            body = page.locator('#newDocModal .template-body')
            body.evaluate("element => element.querySelector('.button-row').insertAdjacentHTML('beforebegin', '<p>Füller</p>'.repeat(60))")
            body.evaluate('element => { element.scrollTop = element.scrollHeight; }')
            button = page.locator('#createNewDoc').bounding_box()
            assert button['y'] >= 0 and button['y'] + button['height'] <= 600
            page.keyboard.press('Escape')
            expect(page.locator('#newDocModal')).to_have_attribute('aria-hidden', 'true')
            browser.close()
    finally:
        app.extensions['material_runtime'].close()


def test_skip_link_and_search_option_are_keyboard_accessible(tmp_path):
    if sync_playwright is None:
        pytest.skip('Playwright fehlt')
    write_qmd(tmp_path / 'unterricht' / 'ab_brueche.qmd', '---\ntitle: Brüche üben\n---\n\nBrüche\n')
    write_qmd(tmp_path / 'unterricht' / 'ab_zahlen.qmd', '---\ntitle: Zahlen\n---\n\nZahlen\n')
    app = create_app(config=AppConfig(tmp_path))
    try:
        with LiveServer(app, free_port()) as url, sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            page = browser.new_page(viewport={'width': 1280, 'height': 900})
            page.add_init_script('localStorage.setItem("material-ui:auto-render", "false")')
            page.goto(url, wait_until='networkidle')
            from playwright.sync_api import expect
            page.keyboard.press('Tab')
            expect(page.locator('.skip-link')).to_be_focused()
            page.keyboard.press('Enter')
            expect(page.locator('#editorHost')).to_be_focused()
            page.locator('#documentSearch').fill('Brüche')
            expect(page.locator('#documentResults .document-option').first).to_be_visible()
            page.keyboard.press('ArrowDown')
            active = page.locator('#documentSearch').get_attribute('aria-activedescendant')
            assert active and active.startswith('document-option-')
            browser.close()
    finally:
        app.extensions['material_runtime'].close()
