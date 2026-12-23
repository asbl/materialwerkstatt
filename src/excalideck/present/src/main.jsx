import React from "react";
import { createRoot } from "react-dom/client";
import "@excalidraw/excalidraw/index.css";
import "./present.css";
import App from "./App.jsx";

// Excalidraw-Schriften aus dem eigenen Bundle (dist/fonts, siehe vite.config.js) statt esm.sh.
// Hier statt Inline-Skript in index.html, damit eine CSP ohne 'unsafe-inline' genügt.
window.EXCALIDRAW_ASSET_PATH = new URL("./", document.baseURI).href;

createRoot(document.getElementById("root")).render(<App />);
