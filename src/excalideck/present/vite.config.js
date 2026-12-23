import { cpSync, existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Excalidraw-Schriften lokal mitliefern (dist/fonts/…), statt sie zur Laufzeit von esm.sh zu
// laden: kein Abruf fremder Server beim Präsentieren (Datenschutz, CSP der Auslieferung).
// Xiaolai (CJK, ~13 MB) bleibt draußen; für chinesische Zeichen greift dann die Systemschrift.
const FONTS = fileURLToPath(new URL("./node_modules/@excalidraw/excalidraw/dist/prod/fonts", import.meta.url));
const localFonts = {
  name: "excalidraw-local-fonts",
  apply: "build",
  writeBundle(options) {
    if (!existsSync(FONTS)) throw new Error("Excalidraw-Schriften fehlen: npm ci ausführen.");
    cpSync(FONTS, `${options.dir}/fonts`, { recursive: true, filter: (src) => !src.includes("/Xiaolai") });
  },
};

export default defineConfig({
  plugins: [react(), localFonts],
  base: "./",
  server: {
    host: "127.0.0.1",
    port: 5180,
    strictPort: true,
  },
});
