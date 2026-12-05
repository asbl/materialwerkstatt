export function createReadingState(book, scope) {
  const legacyKey = `material-ui:schulbuecher:${scope}:${book.id}`;
  const prefix = `material-ui:schulbuecher-v2:${scope}:${encodeURIComponent(book.id)}:`;
  const unsaved = new Map();

  function read() {
    let legacy = {};
    const changes = new Map();
    try {
      legacy = JSON.parse(localStorage.getItem(legacyKey)) || {};
      for (let index = 0; index < localStorage.length; index += 1) {
        const key = localStorage.key(index);
        if (key?.startsWith(prefix)) {
          const value = localStorage.getItem(key);
          if (value !== null) changes.set(key.slice(prefix.length), JSON.parse(value));
        }
      }
    } catch {
      // Bei gesperrtem Speicher bleiben Änderungen im geöffneten Reader verfügbar.
    }

    const { page = 1, bookmarks = [], notes = {}, chapters } = legacy;
    const marked = new Set(bookmarks);
    const state = { page, notes: { ...notes }, chapters };
    for (const [field, value] of [...changes, ...unsaved]) {
      const [kind, number] = field.split(":");
      if (kind === "bookmark") {
        if (value) marked.add(Number(number));
        else marked.delete(Number(number));
      } else if (kind === "note") {
        if (value) state.notes[number] = value;
        else delete state.notes[number];
      } else if (kind === "page" || kind === "chapters" || kind === "zoom") {
        state[kind] = value;
      }
    }
    return { ...state, bookmarks: [...marked] };
  }

  function write(field, value) {
    try {
      // Je Seite und Feld speichern, damit parallele Fenster nur die eigene Änderung schreiben.
      localStorage.setItem(prefix + field, JSON.stringify(value));
      unsaved.delete(field);
    } catch {
      unsaved.set(field, value);
    }
  }

  return { read, write };
}
