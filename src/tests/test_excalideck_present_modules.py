"""Reine Module der Present-App (Projektion, Miniatur-Signaturen, Polling) in Node.

Die Browser-Pruefungen der Present-App liegen in `src/excalideck/present/*_test.py`;
hier laufen die Anteile, die ohne DOM entscheidbar sind.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[1] / "excalideck" / "present" / "src"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js ist nicht installiert")


def run_node(module: str, script: str) -> None:
    url = json.dumps((SOURCE / module).as_uri())
    program = script.replace("MODULE", url)
    result = subprocess.run([NODE, "--input-type=module", "-e", program], capture_output=True, text=True, timeout=20)
    if result.returncode:
        pytest.fail("Node-Skript fehlgeschlagen:\n" + "\n".join(
            line for line in result.stderr.splitlines() if not line.startswith("    at "))[:1500])


@needs_node
def test_frame_signatures_only_change_for_the_touched_slide():
    run_node("presentation-scene.js", '''
import assert from "node:assert/strict";
import { frameSignatures } from MODULE;

const frame = (id, x) => ({ id, type: "frame", x, y: 0, width: 100, height: 100, name: id, version: 1 });

// Zeichnen auf Folie b darf die Signatur von a nicht anfassen.
const frames = [frame("a", 0), frame("b", 200)];
const elements = [frame("a", 0), frame("b", 200),
  { id: "s1", type: "freedraw", frameId: "a", version: 1 },
  { id: "s2", type: "freedraw", frameId: "b", version: 1 }];
const before = frameSignatures(elements, frames);
const after = frameSignatures([frame("a", 0), frame("b", 200),
  { id: "s1", type: "freedraw", frameId: "a", version: 1 },
  { id: "s2", type: "freedraw", frameId: "b", version: 4 }], frames);
assert.equal(before.get("a"), after.get("a"));
assert.notEqual(before.get("b"), after.get("b"));

// Gleichbleibende Versionssumme verdeckt weder Ersatz noch eine neue Schichtung.
const member = { id: "s3", type: "rectangle", frameId: "a", version: 1 };
const combined = [...elements, member];
const signature = scene => frameSignatures(scene, frames).get("a");
assert.notEqual(signature(combined), signature([...elements, { ...member, id: "s4" }]));
assert.notEqual(signature(combined), signature([member, ...elements]));
assert.notEqual(signature(combined), signature([...elements, { ...member, versionNonce: 17 }]));

// Anmerkungen zaehlen bei der Folie aus customData, auch ohne frameId.
const annotated = frameSignatures([frame("a", 0),
  { id: "n", type: "freedraw", customData: { annotationSlide: "a" }, version: 2 }], [frame("a", 0)]);
assert.deepEqual(JSON.parse(annotated.get("a")).map(([id]) => id), ["a", "n"]);

// Geloeschte Elemente aendern die Signatur, sonst bliebe die Miniatur alt.
const removed = frameSignatures([frame("a", 0),
  { id: "s1", type: "freedraw", frameId: "a", version: 1, isDeleted: true }], [frame("a", 0)]);
assert.notEqual(removed.get("a"), before.get("a"));

// Lose Elemente gehoeren ueber ihre Lage zur Folie.
const loose = frameSignatures([frame("a", 0),
  { id: "l", type: "image", x: 10, y: 10, width: 5, height: 5, version: 1 }], [frame("a", 0)]);
assert.deepEqual(JSON.parse(loose.get("a")).map(([id]) => id), ["a", "l"]);

// Ohne Frames ist die Leinwand eine Folie; alles zaehlt zu ihr.
const canvasFrame = { id: "__canvas__", x: 0, y: 0, width: 10, height: 10 };
const canvas = frameSignatures([
  { id: "x", type: "freedraw", version: 2, customData: { annotationSlide: "old-frame" } },
  { id: "y", type: "freedraw", version: 1, frameId: "old-frame" },
  { id: "z", type: "freedraw", version: 1, customData: { solutionStep: 1 } },
], [canvasFrame]);
assert.deepEqual(JSON.parse(canvas.get("__canvas__")).map(([id]) => id), ["x", "y"]);
''')


@needs_node
def test_projection_refresh_skips_work_outside_presentation():
    run_node("presentation-scene.js", '''
import assert from "node:assert/strict";
import { PresentationScene } from MODULE;

const scene = new PresentationScene();
let reads = 0, updates = 0;
scene.native = {
  getSceneElementsIncludingDeleted: () => { reads += 1; return []; },
  getAppState: () => ({ selectedElementIds: {} }),
  updateScene: () => { updates += 1; },
};

// Ohne Praesentationsmodus und ohne ausgeblendete Elemente gibt es nichts zu tun.
scene.configure({ presenting: false, isolate: true, frame: null, revealed: 0 });
scene.refresh("NEVER");
assert.equal(reads, 0);
assert.equal(updates, 0);
''')


@needs_node
def test_projection_refresh_compares_without_json_stringify():
    run_node("presentation-scene.js", '''
import assert from "node:assert/strict";
import { PresentationScene } from MODULE;

const frame = { id: "a", type: "frame", x: 0, y: 0, width: 100, height: 100, name: "a", version: 1, opacity: 100, locked: true };
let elements = [frame,
  { id: "inside", type: "freedraw", frameId: "a", x: 10, y: 10, width: 5, height: 5, opacity: 100, locked: false, version: 1, customData: {} },
  { id: "outside", type: "freedraw", x: 500, y: 500, width: 5, height: 5, opacity: 100, locked: false, version: 1, customData: { presenterAnnotation: true } }];
let updates = 0;
const scene = new PresentationScene();
scene.native = {
  getSceneElementsIncludingDeleted: () => elements,
  getAppState: () => ({ selectedElementIds: {} }),
  // Wie Excalidraw: die Szene uebernimmt die geschriebenen Elemente.
  updateScene: ({ elements: next }) => {
    updates += 1;
    elements = next.map((element, index) => elements[index] ? { ...elements[index], ...element } : element);
  },
};
scene.configure({ presenting: true, isolate: true, frame, revealed: 0 });

// Erster Durchlauf blendet die fremde Folie aus.
scene.refresh("NEVER");
assert.equal(updates, 1);

// Unveraenderte Szene: kein weiteres Schreiben, also keine onChange-Schleife.
scene.refresh("NEVER");
assert.equal(updates, 1);

// Der Vergleich darf nicht ueber JSON laufen: das kostet je Element und Strich Zeit.
const original = JSON.stringify;
let stringify = 0;
JSON.stringify = function (...args) { stringify += 1; return original.apply(this, args); };
try { scene.refresh("NEVER"); } finally { JSON.stringify = original; }
assert.equal(stringify, 0);

// Eine geaenderte Sichtbarkeit muss weiterhin erkannt werden.
elements = elements.map((element) => element.id === "outside"
  ? { ...element, x: 20, y: 20, opacity: 100, locked: false, version: 2 } : element);
scene.refresh("NEVER");
assert.equal(updates, 2);

// Auch eine von Undo wiederhergestellte Projektion im Bearbeitungsmodus auflösen.
scene.configure({ presenting: false, isolate: true, frame, revealed: 0 });
scene.refresh("NEVER");
scene.hidden.clear();
elements = elements.map(element => element.id === "outside"
  ? { ...element, opacity: 0, locked: true, customData: { __excalideckProjection: { opacity: 70, locked: false, hadCustomData: false } } }
  : element);
scene.refresh("NEVER", elements);
assert.equal(elements.find(element => element.id === "outside").opacity, 70);
''')


@needs_node
def test_revision_poll_slows_down_while_the_deck_is_quiet():
    run_node("revision-poll.js", '''
import assert from "node:assert/strict";
import { startRevisionPoll } from MODULE;

let nextTimer;
globalThis.setTimeout = (tick, delay) => {
  assert.equal(nextTimer, undefined);
  return nextTimer = { tick, delay };
};
globalThis.clearTimeout = timer => {
  if (timer === nextTimer) nextTimer = undefined;
};
const tick = async expectedDelay => {
  assert.equal(nextTimer.delay, expectedDelay);
  const { tick } = nextTimer;
  nextTimer = undefined;
  await tick();
};

let result = true;
let signal;
const poll = startRevisionPoll(currentSignal => {
  signal = currentSignal;
  return result;
});
for (let i = 0; i < 3; i++) await tick(5000);
assert.equal(nextTimer.delay, 30000);
poll.resume();
assert.equal(nextTimer.delay, 5000);
for (let i = 0; i < 3; i++) await tick(5000);
result = false;
await tick(30000);
assert.equal(nextTimer.delay, 5000);
result = new Promise(resolve => {
  queueMicrotask(() => { poll.stop(); resolve(true); });
});
await tick(5000);
assert.equal(signal.aborted, true);
assert.equal(nextTimer, undefined);
''')
