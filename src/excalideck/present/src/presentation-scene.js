// Sichtbarkeit ist eine Projektion der Szene, kein Loeschen von Folieninhalten.
// Speicherung, Entwuerfe, Miniaturen und Export erhalten immer die Originalwerte.
export const belongsToSlide = (element, frame) => {
  if (!frame || frame.id === "__canvas__") return true;
  if (element.customData?.annotationSlide) return element.customData.annotationSlide === frame.id;
  if (element.id === frame.id || element.frameId === frame.id) return true;
  if (element.frameId || element.type === "frame") return false;
  const x = element.x + (element.width || 0) / 2, y = element.y + (element.height || 0) / 2;
  return x >= frame.x && x <= frame.x + frame.width && y >= frame.y && y <= frame.y + frame.height;
};
export const solutionStep = (element) => Math.max(0, Math.floor(Number(element.customData?.solutionStep) || 0));

// Reihenfolge, Kennung und Versionsstand der sichtbaren Folieninhalte.
export function frameSignatures(elements, frames) {
  const members = new Map(frames.map((frame) => [frame.id, []]));
  const canvas = members.get("__canvas__");
  for (const element of elements) {
    if (element.isDeleted || solutionStep(element)) continue;
    const signature = [element.id, element.version, element.versionNonce];
    if (canvas) { canvas.push(signature); continue; }
    const owner = element.customData?.annotationSlide || element.frameId || (element.type === "frame" ? element.id : null);
    if (owner) { members.get(owner)?.push(signature); continue; }
    for (const frame of frames) if (belongsToSlide(element, frame)) members.get(frame.id).push(signature);
  }
  return new Map([...members].map(([id, content]) => [id, JSON.stringify(content)]));
}

// Zwei Projektionsstaende sind gleich, wenn Sichtbarkeit und Herkunft passen.
// Verglichen werden Eigenschaften: JSON.stringify je Element und Durchlauf
// kostet bei jedem Strich spuerbar Zeit (gemessen ~16 ms bei 40 Folien).
const sameHint = (before, after) => {
  if (before === after) return true;
  if (!before || !after) return false;
  return before.opacity === after.opacity && before.locked === after.locked
    && before.hadCustomData === after.hadCustomData
    && Boolean(before.nullCustomData) === Boolean(after.nullCustomData);
};

const sameProjection = (before, after) =>
  before.opacity === after.opacity && before.locked === after.locked
  && sameHint(before.customData?.__excalideckProjection, after.customData?.__excalideckProjection);

export class PresentationScene {
  constructor() {
    this.hidden = new Map();
    this.decoded = new WeakMap();
    this.settings = { presenting: false, isolate: true, frame: null, revealed: 0 };
  }
  configure(settings) { this.settings = settings; }
  decode = (elements) => elements.map((element) => {
    const hint = element.customData?.__excalideckProjection;
    const original = hint ?? this.hidden.get(element.id);
    if (!original) return element;
    const cached = this.decoded.get(element);
    if (cached?.version === element.version && cached.nonce === element.versionNonce && cached.original === original) return cached.element;
    const customData = { ...element.customData };
    delete customData.__excalideckProjection;
    const restored = { ...element, opacity: original.opacity, locked: original.locked,
      ...(hint ? { customData: hint.hadCustomData ? hint.nullCustomData ? null : customData : undefined } : {}) };
    this.decoded.set(element, { version: element.version, nonce: element.versionNonce, original, element: restored });
    return restored;
  });
  encode = (elements) => {
    const { presenting, isolate, frame, revealed, revealedByFrame } = this.settings;
    return elements.map((element) => {
      const drawingHere = this.drawing && element.type === "freedraw" &&
        !this.drawing.known.has(element.id) && this.drawing.frameId === frame?.id;
      const hidden = presenting && frame && ((isolate && !drawingHere && !belongsToSlide(element, frame)) || solutionStep(element) > (element.frameId ? revealedByFrame?.[element.frameId] ?? revealed : revealed));
      if (!hidden) { this.hidden.delete(element.id); return element; }
      const old = this.hidden.get(element.id);
      if (!old || old.opacity !== element.opacity || old.locked !== element.locked) {
        this.hidden.set(element.id, { opacity: element.opacity, locked: element.locked });
      }
      return { ...element, opacity: 0, locked: true, customData: { ...element.customData,
        __excalideckProjection: { opacity: element.opacity, locked: element.locked,
          hadCustomData: element.customData !== undefined, nullCustomData: element.customData === null } } };
    });
  };
  bind(native) {
    this.native = native;
    return new Proxy(native, { get: (target, property) => {
      if (property === "getSceneElements") return () => this.decode(target.getSceneElements());
      if (property === "getSceneElementsIncludingDeleted") return () => this.decode(target.getSceneElementsIncludingDeleted());
      if (property === "updateScene") return (update) => target.updateScene({ ...update,
        ...(update.elements ? { elements: this.encode(update.elements) } : {}) });
      const value = target[property];
      return typeof value === "function" ? value.bind(target) : value;
    } });
  }
  refresh(captureUpdate, renderedElements) {
    if (!this.native) return;
    // Ohne Praesentationsmodus und ohne ausgeblendete Elemente gibt es nichts zu
    // projizieren: Der Durchlauf ueber die ganze Szene entfaellt dann.
    if (!this.settings.presenting && this.hidden.size === 0 &&
      !renderedElements?.some((element) => element.customData?.__excalideckProjection)) return;
    const actual = this.native.getSceneElementsIncludingDeleted();
    const encoded = this.encode(this.decode(actual));
    // Nur Werte vergleichen: neue Objektidentitaeten durch Decode sind keine
    // neue Sichtbarkeit und duerfen keine onChange-Schleife ausloesen.
    const selected = this.native.getAppState().selectedElementIds;
    const selectionChanged = Object.entries(selected).some(([id, value]) => value && this.hidden.has(id));
    if (selectionChanged || actual.some((el, i) => !sameProjection(el, encoded[i]))) {
      this.native.updateScene({ elements: encoded, captureUpdate,
        ...(selectionChanged ? { appState: { selectedElementIds: Object.fromEntries(Object.entries(selected).filter(([id]) => !this.hidden.has(id))) } } : {}) });
    }
  }
}
