// Farbschema der Oberflaeche: Betriebsart (System, hell, dunkel) und je ein
// helles und dunkles Theme. Die Farben stehen in app.css (Standardpaletten) und
// app-themes.css (Varianten); hier liegen Kennungen, Namen und die Bedienung.

const MODE_KEY = "material-ui:theme";
const LIGHT_KEY = "material-ui:theme-light";
const DARK_KEY = "material-ui:theme-dark";
const ACCENT_KEY = "material-ui:accent";
const KEYS = [MODE_KEY, LIGHT_KEY, DARK_KEY, ACCENT_KEY];

// Betriebsarten des Umschalters; "system" folgt der Einstellung des Betriebssystems.
export const MODES = [
  { id: "light", label: "Hell" },
  { id: "system", label: "System" },
  { id: "dark", label: "Dunkel" }
];

export const THEMES = [
  { id: "light", scheme: "light", label: "Petrol", description: "Kühles Grau (Standard)" },
  { id: "light-warm", scheme: "light", label: "Honig", description: "Warmes Papierweiß" },
  { id: "light-nord", scheme: "light", label: "Nordlicht", description: "Kühles Blaugrau" },
  { id: "light-contrast", scheme: "light", label: "Klar", description: "Weißes Papier, kräftige Kontraste" },
  { id: "dark", scheme: "dark", label: "Petrol", description: "Dunkles Grau (Standard)" },
  { id: "dark-warm", scheme: "dark", label: "Sepia", description: "Warmes Dunkelbraun" },
  { id: "dark-nord", scheme: "dark", label: "Nordlicht", description: "Blaues Dunkelgrau" },
  { id: "dark-contrast", scheme: "dark", label: "Nacht", description: "Schwarz mit hohen Kontrasten" }
];

const BY_ID = new Map(THEMES.map(theme => [theme.id, theme]));
const DEFAULT_THEME = { light: "light", dark: "dark" };

// Akzentfarbe unabhaengig von der Palette; "theme" behaelt den Akzent der Palette.
// Die hellen und dunklen Farbwerte stehen in app-themes.css.
export const ACCENTS = [
  { id: "theme", label: "Wie Theme", description: "Akzent der gewählten Farbpalette" },
  { id: "petrol", label: "Petrol", description: "Petrol-Türkis" },
  { id: "blue", label: "Blau", description: "Kräftiges Blau" },
  { id: "green", label: "Grün", description: "Ruhiges Grün" },
  { id: "ochre", label: "Ocker", description: "Warmes Ocker" },
  { id: "violet", label: "Violett", description: "Kräftiges Violett" },
  { id: "red", label: "Rot", description: "Kräftiges Rot" }
];

const ACCENT_BY_ID = new Map(ACCENTS.map(accent => [accent.id, accent]));

function stored(key, fallback) {
  try {
    return localStorage.getItem(key) || fallback;
  } catch {
    return fallback;
  }
}

function store(key, value) {
  try {
    localStorage.setItem(key, value);
  } catch {
    // Die Oberflaeche funktioniert auch ohne persistierte Browser-Praeferenz.
  }
}

function knownMode(value) {
  return MODES.some(entry => entry.id === value) ? value : "system";
}

function knownTheme(scheme, value) {
  const theme = BY_ID.get(value);
  return theme && theme.scheme === scheme ? theme.id : DEFAULT_THEME[scheme];
}

function knownAccent(value) {
  return ACCENT_BY_ID.has(value) ? value : "theme";
}

export function createThemeController() {
  const root = document.documentElement;
  const media = window.matchMedia("(prefers-color-scheme: dark)");
  let mode = knownMode(stored(MODE_KEY, "system"));
  let accent = knownAccent(stored(ACCENT_KEY, "theme"));
  const palettes = {
    light: knownTheme("light", stored(LIGHT_KEY, DEFAULT_THEME.light)),
    dark: knownTheme("dark", stored(DARK_KEY, DEFAULT_THEME.dark))
  };

  // Bei "system" entscheidet das Betriebssystem, welche der beiden Paletten gilt.
  function scheme() {
    return mode === "system" ? (media.matches ? "dark" : "light") : mode;
  }

  function activeTheme() {
    return BY_ID.get(palettes[scheme()]) || BY_ID.get(DEFAULT_THEME[scheme()]);
  }

  function describe() {
    const theme = activeTheme();
    const schemeLabel = theme.scheme === "dark" ? "dunkel" : "hell";
    const accentLabel = accent === "theme" ? "" : `, Akzent ${ACCENT_BY_ID.get(accent).label}`;
    return mode === "system"
      ? `Aktiv: ${theme.label} (${schemeLabel})${accentLabel}, folgt dem System.`
      : `Aktiv: ${theme.label} (${schemeLabel})${accentLabel}.`;
  }

  function paint() {
    document.querySelectorAll("#themeToggle [data-theme-option]").forEach(button => {
      button.setAttribute("aria-pressed", String(button.dataset.themeOption === mode));
    });
    document.querySelectorAll("[data-theme-mode]").forEach(button => {
      button.setAttribute("aria-pressed", String(button.dataset.themeMode === mode));
    });
    const active = palettes[scheme()];
    document.querySelectorAll("[data-theme-choice]").forEach(button => {
      button.setAttribute("aria-pressed", String(button.dataset.themeChoice === active));
    });
    document.querySelectorAll("[data-accent-choice]").forEach(button => {
      button.setAttribute("aria-pressed", String(button.dataset.accentChoice === accent));
    });
    const status = document.getElementById("themeStatus");
    if (status) status.textContent = describe();
  }

  function apply() {
    root.dataset.theme = mode === "system" ? "" : mode;
    root.dataset.palette = palettes[scheme()];
    // Ohne eigene Akzentwahl bleibt der Akzent der Palette; das Attribut muss dann
    // fehlen, sonst greifen die Akzentregeln mit leeren Werten.
    if (accent === "theme") delete root.dataset.accent;
    else root.dataset.accent = accent;
    paint();
  }

  function select(next) {
    mode = knownMode(next);
    store(MODE_KEY, mode);
    apply();
    return mode;
  }

  function selectAccent(id) {
    accent = knownAccent(id);
    store(ACCENT_KEY, accent);
    apply();
    return accent;
  }

  // Ein Theme zu waehlen setzt auch die Betriebsart: das Ergebnis ist sofort sichtbar.
  function selectTheme(id) {
    const theme = BY_ID.get(id);
    if (!theme) return mode;
    palettes[theme.scheme] = theme.id;
    store(theme.scheme === "light" ? LIGHT_KEY : DARK_KEY, theme.id);
    return select(theme.scheme);
  }

  function modeButton(entry) {
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.themeMode = entry.id;
    button.setAttribute("aria-pressed", "false");
    button.textContent = entry.id === "system" ? "System (automatisch)" : entry.label;
    button.addEventListener("click", () => select(entry.id));
    return button;
  }

  function themeButton(theme) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "theme-card";
    button.dataset.themeChoice = theme.id;
    button.setAttribute("aria-pressed", "false");
    button.title = theme.description;
    const swatch = document.createElement("span");
    swatch.className = "theme-swatch";
    // Die Palette des Themes faerbt die Vorschau (app-themes.css).
    swatch.dataset.themePreview = theme.id;
    swatch.setAttribute("aria-hidden", "true");
    const text = document.createElement("span");
    text.className = "theme-card-text";
    const name = document.createElement("strong");
    name.textContent = theme.label;
    const hint = document.createElement("small");
    hint.textContent = theme.description;
    text.append(name, hint);
    button.append(swatch, text);
    button.addEventListener("click", () => selectTheme(theme.id));
    return button;
  }

  function accentButton(entry) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "accent-choice";
    button.dataset.accentChoice = entry.id;
    button.setAttribute("aria-pressed", "false");
    button.title = entry.description;
    const dot = document.createElement("span");
    dot.className = "accent-dot";
    // Der Punkt traegt den hellen oder dunklen Wert des Akzents (app-themes.css).
    if (entry.id !== "theme") dot.dataset.accentPreview = entry.id;
    dot.setAttribute("aria-hidden", "true");
    const label = document.createElement("span");
    label.textContent = entry.label;
    button.append(dot, label);
    button.addEventListener("click", () => selectAccent(entry.id));
    return button;
  }

  // Reiter „Darstellung“: Auswahl aus dem Katalog oben, keine Farben hier.
  function renderSettings() {
    const modes = document.getElementById("themeModes");
    const lights = document.getElementById("themeLightChoices");
    const darks = document.getElementById("themeDarkChoices");
    const accents = document.getElementById("themeAccents");
    if (!modes || !lights || !darks) return;
    if (!modes.childElementCount) MODES.forEach(entry => modes.append(modeButton(entry)));
    for (const [container, scheme] of [[lights, "light"], [darks, "dark"]]) {
      if (container.childElementCount) continue;
      THEMES.filter(theme => theme.scheme === scheme).forEach(theme => container.append(themeButton(theme)));
    }
    if (accents && !accents.childElementCount) ACCENTS.forEach(entry => accents.append(accentButton(entry)));
  }

  function init() {
    renderSettings();
    document.querySelectorAll("#themeToggle [data-theme-option]").forEach(button => {
      button.addEventListener("click", () => select(button.dataset.themeOption));
    });
    media.addEventListener("change", () => {
      if (mode === "system") apply();
    });
    // Weitere Fenster uebernehmen eine Aenderung sofort, ohne Neuladen.
    window.addEventListener("storage", event => {
      if (!KEYS.includes(event.key)) return;
      mode = knownMode(stored(MODE_KEY, "system"));
      accent = knownAccent(stored(ACCENT_KEY, "theme"));
      palettes.light = knownTheme("light", stored(LIGHT_KEY, DEFAULT_THEME.light));
      palettes.dark = knownTheme("dark", stored(DARK_KEY, DEFAULT_THEME.dark));
      apply();
    });
    apply();
  }

  return { init, select, selectTheme, selectAccent, apply, refresh: paint };
}
