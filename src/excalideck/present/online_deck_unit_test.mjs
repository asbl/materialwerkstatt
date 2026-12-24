import assert from "node:assert/strict";
import { onlineDeckUrl, onlineSaveUrl } from "./src/online-deck.js";

const base = "https://material.it-teaching.de/present/index.html?deck=x";
assert.equal(onlineDeckUrl("/klasse-05/material/e1/slide.excalidraw", base).href,
  "https://material.it-teaching.de/klasse-05/material/e1/slide.excalidraw");
assert.equal(onlineDeckUrl("../klasse-05/lehrkraft/e1/slide.lehrkraft.excalidraw#x", base).pathname,
  "/klasse-05/lehrkraft/e1/slide.lehrkraft.excalidraw");
assert.equal(onlineDeckUrl("https://evil.example/slide.excalidraw", base), null);
assert.equal(onlineDeckUrl("//evil.example/slide.excalidraw", base), null);
assert.equal(onlineDeckUrl("javascript:alert(1)//.excalidraw", base), null);
assert.equal(onlineDeckUrl("/klasse-05/manifest.json", base), null);
assert.equal(onlineDeckUrl("", base), null);
const viewer = "https://classroom.example.org/classroom/inhalt/t/viewer/excalideck/index.html";
assert.equal(onlineSaveUrl("../../speichern", viewer).pathname, "/classroom/inhalt/t/speichern");
assert.equal(onlineSaveUrl("https://evil.example/speichern", viewer), null);
assert.equal(onlineSaveUrl("/classroom/logout", viewer), null);
assert.equal(onlineSaveUrl(null, viewer), null);
console.log("online-deck ok");
