// Dauerhafte Unittests fuer die reinen Geometrie-Module (ohne Browser):
//   env -u LD_LIBRARY_PATH node shape_lasso_unit_test.mjs
// Deckt die Audit-Befunde ab: Dreiecke (rechtwinklig, 30-60-90, spitze
// Spitze), Rechteck ab Seitenmitte, Kreis, Ellipse, rotiertes Rechteck,
// Linie, Kritzel/Tap/Zickzack bleiben Freihand; Lasso-Polygon-Treffer inkl.
// echter Strichpunkte und Segment-Schnitte.
import { recognizeStroke, recognizeElement } from "./src/shape-recognition.js";
import { pointInPolygon, elementsInPolygon, polygonArea, elementHitsPolygon } from "./src/lasso.js";

let failures = 0;
const check = (name, cond, detail = "") => {
  console.log(`[${cond ? "PASS" : "FAIL"}] ${name} ${detail}`);
  if (!cond) failures += 1;
};

const circle = (cx, cy, r, n = 48, jitter = 0) =>
  Array.from({ length: n }, (_, i) => {
    const a = (i / n) * 2 * Math.PI;
    const rr = r + (jitter ? Math.sin(i * 7.3) * jitter : 0);
    return [cx + rr * Math.cos(a), cy + rr * Math.sin(a)];
  });

// Geschlossene Figur entlang ihrer Kanten zeichnen (Startpunkt wählbar).
const polygonPath = (corners, startIndex = 0, perEdge = 8, close = true) => {
  const pts = [];
  const n = corners.length;
  for (let e = 0; e < n; e += 1) {
    const a = corners[(startIndex + e) % n];
    const b = corners[(startIndex + e + 1) % n];
    for (let i = 0; i < perEdge; i += 1) pts.push([a[0] + ((b[0] - a[0]) * i) / perEdge, a[1] + ((b[1] - a[1]) * i) / perEdge]);
  }
  if (close) pts.push(corners[startIndex].slice());
  return pts;
};

// --- Linie ---
{
  const pts = Array.from({ length: 20 }, (_, i) => [i * 10, Math.sin(i) * 1.2]);
  const s = recognizeStroke(pts, { minLength: 30 });
  check("Linie erkannt", s?.type === "line" && s.points.length === 2, JSON.stringify(s));
}
// --- Kreis / Ellipse ---
{
  const s = recognizeStroke(circle(200, 200, 100), { minLength: 30 });
  check("Kreis erkannt", s?.type === "ellipse" && Math.abs(s.width - 200) < 12 && Math.abs(s.height - 200) < 12, JSON.stringify(s && { t: s.type, w: s.width, h: s.height }));
}
{
  const pts = Array.from({ length: 64 }, (_, i) => { const a = (i / 64) * 2 * Math.PI; return [200 + 160 * Math.cos(a), 200 + 80 * Math.sin(a)]; });
  const s = recognizeStroke(pts, { minLength: 30 });
  check("Breite Ellipse (2:1) erkannt", s?.type === "ellipse" && s.width > 310 && s.height > 150, JSON.stringify(s && { t: s.type, w: s.width, h: s.height }));
}
// --- Dreiecke (Audit-Faelle) ---
{
  const cases = {
    "gleichseitig": [[100, 300], [300, 300], [200, 126.8]],
    "rechtwinklig": [[100, 100], [300, 100], [100, 300]],
    "30-60-90": [[100, 400], [100 + 300 * Math.cos(Math.PI / 6), 400 - 300 * Math.sin(Math.PI / 6)], [100, 100]],
    "gleichschenklig spitze Spitze": [[100, 400], [500, 400], [300, 100]],
  };
  for (const [name, corners] of Object.entries(cases)) {
    const s = recognizeStroke(polygonPath(corners), { minLength: 30 });
    check(`Dreieck erkannt: ${name}`, s?.type === "line" && s.points.length === 4, JSON.stringify(s && { t: s.type, n: s.points?.length }));
  }
}
// --- Rechteck (Audit-Faelle: Start an Ecke vs. mittig auf Seite) ---
{
  const corners = [[100, 100], [400, 100], [400, 300], [100, 300]];
  for (const start of [0, 1]) {
    const s = recognizeStroke(polygonPath(corners, start), { minLength: 30 });
    check(`Rechteck erkannt (Start Ecke ${start})`, s?.type === "rectangle" && s.width > 290 && s.width < 310 && s.height > 190 && s.height < 210, JSON.stringify(s && { t: s.type, w: s.width, h: s.height }));
  }
  // Start mittig auf der oberen Seite: Kante faengt zwischen zwei Ecken an.
  const midStart = polygonPath(corners, 0);
  const cut = midStart.findIndex((p) => Math.abs(p[0] - 250) < 1 && Math.abs(p[1] - 100) < 1);
  const rotated = cut >= 0 ? [...midStart.slice(cut), ...midStart.slice(0, cut)] : midStart;
  const s = recognizeStroke(rotated, { minLength: 30 });
  check("Rechteck erkannt (Start mittig auf Seite)", s?.type === "rectangle", JSON.stringify(s && { t: s.type }));
}
// --- Rotiertes Rechteck -> Viereck als geschlossene Linie ---
{
  const rot = 30 * Math.PI / 180;
  const corners = [[0, -80], [80, 0], [0, 80], [-80, 0]].map(([x, y]) => [200 + x * Math.cos(rot) - y * Math.sin(rot), 200 + x * Math.sin(rot) + y * Math.cos(rot)]);
  const s = recognizeStroke(polygonPath(corners), { minLength: 30 });
  check("Rotiertes Rechteck -> Viereck-Linie", s?.type === "line" && s.points.length === 5, JSON.stringify(s && { t: s.type, n: s.points?.length }));
}
// --- Negativ: Kritzel, Tap, Zickzack ---
{
  const squiggle = Array.from({ length: 60 }, (_, i) => [100 + 80 * Math.sin(i * 1.7), 100 + 60 * Math.cos(i * 2.3) * Math.sin(i)]);
  check("Kritzel bleibt Freihand", recognizeStroke(squiggle, { minLength: 30 }) === null);
  check("Tap bleibt Freihand", recognizeStroke([[100, 100], [101, 100], [100, 101], [101, 101]], { minLength: 30 }) === null);
  const zigzag = Array.from({ length: 30 }, (_, i) => [i * 8, i % 2 ? 60 : 0]);
  check("Zickzack bleibt Freihand", recognizeStroke(zigzag, { minLength: 30 }) === null);
}
// --- recognizeElement mit relativen Punkten ---
{
  const el = { x: 500, y: 400, points: circle(0, 0, 80) };
  const s = recognizeElement(el, { minLength: 30 });
  check("recognizeElement Ellipse", s?.type === "ellipse" && Math.abs(s.x - 420) < 8 && Math.abs(s.y - 320) < 8 && Math.abs(s.width - 160) < 10, JSON.stringify(s && { x: s.x, y: s.y, w: s.width }));
}
// --- Lasso: Punkt im Polygon / Flaeche ---
{
  const poly = [[0, 0], [100, 0], [100, 100], [0, 100]];
  check("pointInPolygon innen", pointInPolygon([50, 50], poly) === true);
  check("pointInPolygon aussen", pointInPolygon([150, 50], poly) === false);
  check("polygonArea Quadrat", Math.abs(polygonArea(poly) - 10000) < 1e-9);
}
// --- Lasso: Bounding-Box-Fallback ---
{
  const poly = [[0, 0], [100, 0], [100, 100], [0, 100]];
  const elements = [
    { id: "in", x: 10, y: 10, width: 20, height: 20 },
    { id: "out", x: 200, y: 200, width: 20, height: 20 },
    { id: "corner", x: 90, y: 90, width: 30, height: 30 },
    { id: "locked", x: 10, y: 10, width: 20, height: 20, locked: true },
    { id: "deleted", x: 10, y: 10, width: 20, height: 20, isDeleted: true },
  ];
  const hit = elementsInPolygon(elements, poly).map((e) => e.id);
  check("elementsInPolygon (BBox)", JSON.stringify(hit.sort()) === JSON.stringify(["corner", "in"]), JSON.stringify(hit));
}
// --- Lasso: echte Strichpunkte (Audit: diagonaler Strich daneben nicht treffen) ---
{
  // Diagonaler Freihandstrich von (200,200) nach (400,400).
  const stroke = { id: "stroke", type: "freedraw", x: 200, y: 200, width: 200, height: 200,
    points: Array.from({ length: 21 }, (_, i) => [i * 10, i * 10]) };
  // Lasso komplett neben dem Strich (x 450..550): darf nicht treffen.
  const beside = [[450, 150], [550, 150], [550, 250], [450, 250]];
  check("Lasso neben Diagonalstrich trifft nicht", !elementHitsPolygon(stroke, beside));
  // Lasso um die untere Ecke des Strichs: Punkt (390,390) liegt drin.
  const around = [[350, 350], [430, 350], [430, 430], [350, 430]];
  check("Lasso um Strichende trifft", elementHitsPolygon(stroke, around));
  // Lasso, das den Strich kreuzt, aber keinen Strichpunkt enthaelt: Segment-Schnitt.
  const crossing = [[250, 350], [350, 350], [350, 450], [250, 450]]; // horizontale Linie y=350 schneidet Strich y=x bei (350,350)
  check("Lasso kreuzt Strich (Segment-Schnitt)", elementHitsPolygon(stroke, crossing));
  // Strich von rechts nach links gezeichnet (negative relative Koordinaten).
  const rtl = { id: "rtl", type: "freedraw", x: 400, y: 400, width: -200, height: -200,
    points: Array.from({ length: 21 }, (_, i) => [-i * 10, -i * 10]) };
  check("Lasso trifft Strich mit negativen relativen Punkten", elementHitsPolygon(rtl, around));
  check("Lasso neben rueckwaerts-Strich trifft nicht", !elementHitsPolygon(rtl, beside));
}

process.exit(failures ? 1 : 0);
