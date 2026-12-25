import { resolve } from "node:path";

export default {
  build: {
    lib: {
      entry: resolve(__dirname, "src/main.js"),
      name: "MaterialEditor",
      formats: ["iife"],
      fileName: () => "editor.bundle.js"
    },
    // Ein Artefakt für Material-UI (offline) und Classroom (online).
    outDir: resolve(__dirname, "../material_editor/static"),
    emptyOutDir: false,
    minify: true,
    sourcemap: false
  }
};
