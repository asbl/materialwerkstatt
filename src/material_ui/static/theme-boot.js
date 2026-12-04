// Setzt das gespeicherte Farbschema, bevor die Stylesheets greifen. Ohne dieses
// Skript blitzt beim Laden kurz die Standardpalette auf, weil das Modul
// static/theme.js erst nach dem ersten Aufbau laeuft. Nur lesen und setzen:
// Katalog, Pruefung und Bedienung stehen in theme.js, das die Attribute danach
// erneut setzt.
(function () {
  try {
    var root = document.documentElement;
    var mode = localStorage.getItem("material-ui:theme");
    var fixed = mode === "light" || mode === "dark";
    root.setAttribute("data-theme", fixed ? mode : "");
    var scheme = fixed ? mode : (window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
    var palette = localStorage.getItem("material-ui:theme-" + scheme);
    // Nur Paletten desselben Farbschemas (Kennungen beginnen mit "light"/"dark");
    // alles andere faellt bis zur Pruefung in theme.js auf die Standardfarben zurueck.
    if (palette && palette.indexOf(scheme) === 0) root.setAttribute("data-palette", palette);
    var accent = localStorage.getItem("material-ui:accent");
    if (accent && accent !== "theme") root.setAttribute("data-accent", accent);
  } catch (error) {
    // Ohne localStorage gilt das Standardfarbschema aus app.css.
  }
})();
