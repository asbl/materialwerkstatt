// Lasso-Auswahl: freie Auswahl per Umfahren. Reine Funktionen ohne
// Excalidraw-Import, damit sie isoliert testbar sind.

// Ray-Casting: liegt der Punkt im Polygon?
export function pointInPolygon([px, py], polygon) {
  let inside = false;
  for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i, i += 1) {
    const [xi, yi] = polygon[i];
    const [xj, yj] = polygon[j];
    if (yi > py !== yj > py && px < ((xj - xi) * (py - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

// Schneiden sich die Strecken a-b und c-d (echte Ueberkreuzung)?
function segmentsIntersect(a, b, c, d) {
  const cross = (o, p, q) => (p[0] - o[0]) * (q[1] - o[1]) - (p[1] - o[1]) * (q[0] - o[0]);
  const d1 = cross(c, d, a);
  const d2 = cross(c, d, b);
  const d3 = cross(a, b, c);
  const d4 = cross(a, b, d);
  return ((d1 > 0 && d2 < 0) || (d1 < 0 && d2 > 0)) && ((d3 > 0 && d4 < 0) || (d3 < 0 && d4 > 0));
}

// Absolute Szene-Koordinaten der Element-Punkte (bei freedraw/line/arrow sind
// die Punkte relativ zu x/y und duerfen auch negativ sein).
const absolutePoints = (el) => Array.isArray(el.points) && el.points.length
  ? el.points.map(([px, py]) => [el.x + px, el.y + py])
  : null;

// Geometrisch korrekte Trefferpruefung: Ein Element gilt als getroffen, wenn ein
// eigener Punkt im Polygon liegt, eine eigene Strecke eine Polygonkante schneidet
// oder umgekehrt (Mittelpunkt/Ecken/Polygon-in-Bounding-Box als Fallback).
export function elementHitsPolygon(el, polygon) {
  const pts = absolutePoints(el);
  if (pts && pts.length > 1) {
    if (pts.some((p) => pointInPolygon(p, polygon))) return true;
    for (let i = 1; i < pts.length; i += 1) {
      for (let j = 0, k = polygon.length - 1; j < polygon.length; k = j, j += 1) {
        if (segmentsIntersect(pts[i - 1], pts[i], polygon[k], polygon[j])) return true;
      }
    }
  }
  const x0 = el.x;
  const y0 = el.y;
  const x1 = el.x + (el.width || 0);
  const y1 = el.y + (el.height || 0);
  if (pointInPolygon([(x0 + x1) / 2, (y0 + y1) / 2], polygon)) return true;
  if ([[x0, y0], [x1, y0], [x0, y1], [x1, y1]].some((c) => pointInPolygon(c, polygon))) return true;
  return polygon.some(([px, py]) => px >= x0 && px <= x1 && py >= y0 && py <= y1);
}

// Alle nicht gelockten, nicht geloeschten Elemente, die das Lasso-Polygon
// tatsaechlich beruehren. Gelockte Elemente (Folienhintergrund, in der
// Projektion ausgeblendete Inhalte) sind nie dabei.
export function elementsInPolygon(elements, polygon) {
  if (!polygon || polygon.length < 3) return [];
  return elements.filter((el) => !el.isDeleted && !el.locked && elementHitsPolygon(el, polygon));
}

// Flaeche des Polygons (Shoelace); kleine "Klicks" sollen nicht als Lasso gelten.
export function polygonArea(polygon) {
  let area = 0;
  for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i, i += 1) {
    area += (polygon[j][0] + polygon[i][0]) * (polygon[j][1] - polygon[i][1]);
  }
  return Math.abs(area / 2);
}
