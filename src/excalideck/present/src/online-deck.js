// Online-Modus: erlaubte Deck-Adresse aus ?deck= bestimmen (rein, ohne DOM, testbar mit node).
// Nur dieselbe Herkunft wie die App und nur .excalidraw – die App soll keine fremden
// Inhalte präsentieren und die CSP der Auslieferung erlaubt ohnehin nur eigene Abrufe.
export function onlineDeckUrl(value, base) {
  if (typeof value !== "string" || !value || value.length > 2048) return null;
  let url;
  try { url = new URL(value, base); } catch { return null; }
  if (url.origin !== new URL(base).origin || !/^https?:$/.test(url.protocol)) return null;
  if (!url.pathname.toLowerCase().endsWith(".excalidraw")) return null;
  url.hash = "";
  return url;
}

// ?save=<URL>: „Speichern“ schickt das Deck an die ausliefernde Anwendung statt eine Datei zu laden.
// Nur dieselbe Herkunft und nur ein Pfad auf /speichern.
export function onlineSaveUrl(value, base) {
  if (typeof value !== "string" || !value || value.length > 2048) return null;
  let url;
  try { url = new URL(value, base); } catch { return null; }
  if (url.origin !== new URL(base).origin || !/^https?:$/.test(url.protocol)) return null;
  if (!url.pathname.endsWith("/speichern")) return null;
  url.hash = "";
  return url;
}
