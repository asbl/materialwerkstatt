// Formerkennung fuer Freihand-Striche (freedraw): nach dem Loslassen wird ein
// Strich, der eindeutig eine Linie, einen Kreis/eine Ellipse, ein Dreieck oder
// ein Rechteck beschreibt, in das passende saubere Excalidraw-Element umgewandelt.
// Reine Funktionen ohne Excalidraw-Import, damit sie isoliert testbar sind.

const dist = ([ax, ay], [bx, by]) => Math.hypot(ax - bx, ay - by);

// Perpendicularer Abstand eines Punkts von der Strecke a-b.
const pointToSegment = (p, a, b) => {
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  const len2 = dx * dx + dy * dy;
  if (!len2) return dist(p, a);
  const t = Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / len2));
  return dist(p, [a[0] + t * dx, a[1] + t * dy]);
};

// Ramer-Douglas-Peucker auf einer geschlossenen Punktfolge (erster Punkt am
// Ende wiederholt), damit Ecken am "Naht" nicht verloren gehen.
function simplifyClosed(points, epsilon) {
  const closed = [...points, points[0]];
  const keep = new Array(closed.length).fill(false);
  keep[0] = keep[closed.length - 1] = true;
  const stack = [[0, closed.length - 1]];
  while (stack.length) {
    const [first, last] = stack.pop();
    let maxDist = 0;
    let index = -1;
    for (let i = first + 1; i < last; i += 1) {
      const d = pointToSegment(closed[i], closed[first], closed[last]);
      if (d > maxDist) { maxDist = d; index = i; }
    }
    if (maxDist > epsilon && index > 0) {
      keep[index] = true;
      stack.push([first, index], [index, last]);
    }
  }
  return closed.filter((_, i) => keep[i]).slice(0, -1);
}

// Ecken im Uhrzeigersinn um den Schwerpunkt ordnen, damit das Polygon korrekt
// verbunden wird.
function orderCorners(corners) {
  const cx = corners.reduce((s, p) => s + p[0], 0) / corners.length;
  const cy = corners.reduce((s, p) => s + p[1], 0) / corners.length;
  return [...corners].sort((a, b) => Math.atan2(a[1] - cy, a[0] - cx) - Math.atan2(b[1] - cy, b[0] - cx));
}

function polygonElement(corners) {
  const ordered = orderCorners(corners);
  const [x, y] = ordered[0];
  const points = ordered.map(([px, py]) => [px - x, py - y]);
  points.push([0, 0]); // geschlossen
  return { type: "line", x, y, points };
}

// points: absolute Szene-Koordinaten [[x, y], ...]. Rueckgabe: Element-Skelett
// (type + Geometrie) oder null, wenn der Strich keine erkannte Form ist.
export function recognizeStroke(points, { minLength = 30 } = {}) {
  if (!Array.isArray(points) || points.length < 4) return null;
  const xs = points.map((p) => p[0]);
  const ys = points.map((p) => p[1]);
  const minX = Math.min(...xs);
  const maxX = Math.max(...xs);
  const minY = Math.min(...ys);
  const maxY = Math.max(...ys);
  const w = maxX - minX;
  const h = maxY - minY;
  // Punkt/Tipp-Geste: zu klein zum Erkennen.
  if (w < minLength * 0.35 && h < minLength * 0.35) return null;
  let length = 0;
  for (let i = 1; i < points.length; i += 1) length += dist(points[i - 1], points[i]);
  if (length < minLength) return null;
  const first = points[0];
  const last = points[points.length - 1];
  const gap = dist(first, last);
  // Geschlossen nur bei kleiner Luecke relativ zur Ausdehnung (ein Zickzack hat
  // zwar grosse Laenge, aber eine grosse Luecke zwischen Anfang und Ende).
  const closed = gap < Math.max(6, 0.3 * Math.max(w, h)) && gap < 0.35 * length;
  if (!closed) {
    // Offen: erkannte Strecke, wenn alle Punkte nahe der Verbindungsgeraden.
    const chord = dist(first, last);
    if (chord < minLength * 0.8) return null;
    let maxDev = 0;
    for (const p of points) maxDev = Math.max(maxDev, pointToSegment(p, first, last));
    if (maxDev < Math.max(3, chord * 0.06)) {
      return { type: "line", x: first[0], y: first[1], points: [[0, 0], [last[0] - first[0], last[1] - first[1]]] };
    }
    return null;
  }
  // Geschlossen: Ecken per k-Cosinus auf dem Ring finden. Der Ring wird dazu
  // nicht an der Startposition aufgeschnitten (die Naht ist sonst eine falsche
  // Zusatz-Ecke); der Winkel wird ueber Nachbarn im Abstand k gemessen, damit
  // auch leicht gerundete Ecken (volle Richtungsaenderung) sicher erkannt werden.
  const diag = Math.hypot(w, h);
  const ring = simplifyClosed(points, 0.015 * diag);
  const sharp = [];
  if (ring.length >= 3) {
    const n = ring.length;
    const k = Math.max(1, Math.round(n * 0.06));
    const cornerAngle = (i) => {
      const p = ring[i];
      const prev = ring[(i - k + n) % n];
      const next = ring[(i + k) % n];
      const v1 = [prev[0] - p[0], prev[1] - p[1]];
      const v2 = [next[0] - p[0], next[1] - p[1]];
      return Math.atan2(Math.abs(v1[0] * v2[1] - v1[1] * v2[0]), v1[0] * v2[0] + v1[1] * v2[1]);
    };
    // Ecke = Richtungsaenderung > 60 Grad, also Winkel zwischen den Nachbarn < 120 Grad.
    const candidates = [];
    for (let i = 0; i < n; i += 1) {
      const angle = cornerAngle(i);
      if (angle < Math.PI - 1.05) candidates.push({ i, turn: Math.PI - angle });
    }
    candidates.sort((a, b) => b.turn - a.turn);
    // Mehrere Kandidaten derselben (gerundeten) Ecke geometrisch zusammenfassen:
    // Punkte naeher als 5 % der Diagonale zaehlen als eine Ecke (staerkster Winkel gewinnt).
    for (const c of candidates) {
      const near = sharp.some((pt) => dist(pt, ring[c.i]) < 0.05 * diag);
      if (!near) sharp.push(ring[c.i]);
    }
  }
  if (sharp.length === 3) return polygonElement(sharp);
  if (sharp.length === 4) {
    // Achsenparallel, wenn jede Kante der Ecken horizontal oder vertikal ist.
    const ordered = orderCorners(sharp);
    const tol = 0.08 * diag;
    const axisAligned = ordered.every((c, i) => {
      const next = ordered[(i + 1) % ordered.length];
      return Math.abs(c[0] - next[0]) < tol || Math.abs(c[1] - next[1]) < tol;
    });
    if (axisAligned) return { type: "rectangle", x: minX, y: minY, width: w, height: h };
    return polygonElement(sharp);
  }
  // Kreis/Ellipse: auf die Bounding-Box normierte Radien streuen wenig.
  const cx = (minX + maxX) / 2;
  const cy = (minY + maxY) / 2;
  const norm = points.map((p) => Math.hypot((p[0] - cx) / (w / 2), (p[1] - cy) / (h / 2)));
  const mean = norm.reduce((s, r) => s + r, 0) / norm.length;
  const std = Math.sqrt(norm.reduce((s, r) => s + (r - mean) ** 2, 0) / norm.length);
  if (diag >= minLength && mean > 0.5 && std / mean < 0.2 && w / h > 0.45 && w / h < 2.2) {
    return { type: "ellipse", x: minX, y: minY, width: w, height: h };
  }
  return null;
}

// Ein komplettes freedraw-Element (Punkte relativ zu x/y) pruefen.
export function recognizeElement(element, options) {
  const points = (element.points ?? []).map(([px, py]) => [element.x + px, element.y + py]);
  return recognizeStroke(points, options);
}
