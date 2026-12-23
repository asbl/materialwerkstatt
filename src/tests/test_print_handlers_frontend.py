from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "material_ui/static"


def run_node(args: list[str]) -> subprocess.CompletedProcess:
    """Node ausführen; bei Loader-Fehlern (fremde libstdc++ im LD_LIBRARY_PATH) ohne LD_LIBRARY_PATH erneut."""
    result = subprocess.run(["node", *args], capture_output=True, text=True, timeout=30)
    if result.returncode != 0 and os.environ.get("LD_LIBRARY_PATH") and "not found" in result.stderr:
        env = {key: value for key, value in os.environ.items() if key != "LD_LIBRARY_PATH"}
        result = subprocess.run(["node", *args], capture_output=True, text=True, timeout=30, env=env)
    return result


def test_print_handler_registry_last_wins_and_unregisters():
    if not shutil.which("node"):
        pytest.skip("Node.js ist nicht installiert")
    script = f"""
import assert from 'node:assert/strict';
import {{ createPrintHandlerRegistry }} from {json.dumps((STATIC / 'print-handlers.js').as_uri())};
const registry = createPrintHandlerRegistry();
assert.equal(registry.active(), null);
assert.throws(() => registry.register({{ id: 'kaputt' }}));
const first = registry.register({{ id: 'a', print: () => true }});
const second = registry.register({{ id: 'b', print: () => false }});
assert.equal(registry.active().id, 'b');
second();
second();
assert.equal(registry.active().id, 'a');
first();
assert.equal(registry.active(), null);
"""
    result = run_node(["--input-type=module", "-e", script])
    assert result.returncode == 0, result.stderr


def test_print_button_offers_plugin_handler_before_browser_dialog():
    source = (STATIC / "app.js").read_text(encoding="utf-8")
    body = source[source.index("async function printCurrentPdf()"):source.index("async function browserPrintPdf(")]
    assert body.index("printHandlers.active()") < body.index("await browserPrintPdf(url, empfehlung)")
    assert "if (handled !== false)" in body and "return;" in body
    assert "plugin-print-handlers" in json.loads((STATIC / "api-contract.json").read_text())["capabilities"]


def test_browser_print_uses_current_preview_only():
    if not shutil.which("node"):
        pytest.skip("Node.js ist nicht installiert")
    source = (STATIC / "app.js").read_text(encoding="utf-8")
    body = source[source.index("async function browserPrintPdf("):source.index("function setStatus(")]
    script = """
import assert from 'node:assert/strict';
const url = new URL('http://localhost/api/pdf?path=test.pdf&v=1');
const calls = [];
const state = {};
const elements = { pdfPreview: { src: url.href + '#toolbar=0', contentWindow: {
  focus: () => calls.push('focus'), print: () => calls.push('print'),
} } };
class CustomEvent { constructor(type) { this.type = type; } }
const document = { dispatchEvent: event => calls.push(event.type) };
const setStatus = () => calls.push('status');
const window = { open: () => calls.push('open') };
""" + body + """
await browserPrintPdf(url);
assert.deepEqual(calls, ['focus', 'print', 'material:print-started']);
calls.length = 0;
elements.pdfPreview.src = url.href + '2';
await browserPrintPdf(url);
assert.deepEqual(calls, ['status']);
calls.length = 0;
elements.pdfPreview.src = url.href;
elements.pdfPreview.contentWindow.print = () => { throw new Error('blocked'); };
await browserPrintPdf(url);
assert.deepEqual(calls, ['focus', 'status', 'open']);
"""
    result = run_node(["--input-type=module", "-e", script])
    assert result.returncode == 0, result.stderr


def test_print_started_event_fires_exactly_once_per_print():
    source = (STATIC / "app.js").read_text(encoding="utf-8")
    start = source.index("async function printCurrentPdf()")
    body = source[start:source.index("async function browserPrintPdf(")]
    fallback = source[source.index("async function browserPrintPdf("):]
    dispatch = 'dispatchEvent(new CustomEvent("material:print-started"'
    # Plugin-Handler ohne browserPrint(): der Kern feuert material:print-started selbst ...
    assert body.count(dispatch) == 1
    # ... aber nicht doppelt, wenn der Handler doch browserPrint() nutzt
    assert "browserPrintUsed" in body
    # Browser-Fallback feuert weiterhin selbst (nach erfolgreichem Laden des Frames)
    assert fallback.count(dispatch) == 1
