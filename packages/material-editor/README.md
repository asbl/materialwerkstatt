# material-editor

Ein Editor für zwei Anwendungen: CodeMirror 6, Tastenkürzel, Shortcut-Katalog und Aussehen liegen
nur in `src/editor-app/`. `inv editor-bundle` baut daraus `src/material_editor/static/editor.bundle.js`.

Zum Paket gehören auch Teile des Editorrahmens: Bausteinauswahl (`bausteine.js`), Vergleich
(`vergleich.js`), Entwurfsablage (`entwuerfe.js`) und die geteilte Ansicht (`teilung.js`).

- **Materialwerkstatt:** nutzt die Datei direkt. Änderungen sind nach dem Bau und Neuladen da.
- **Classroom (Rust):** bindet diesen Ordner als Crate auf einem festen Commit ein. `BUNDLE` enthält
  das gebaute Bundle; Aktualisieren heißt, `rev` in `Cargo.toml` anzuheben.

  ```
  material-editor = { git = "https://github.com/asbl/materialwerkstatt", rev = "<commit>" }
  ```

- **Classroom (Python, älter):** installiert `src/material_editor` als Paket aus einem festen Commit, wie Core und
  Frontend auch. Eine Änderung kommt an, wenn dort der Commit angehoben wird:

  ```
  material-editor @ https://github.com/asbl/materialwerkstatt/archive/<commit>.tar.gz#subdirectory=packages/material-editor
  ```

  Die Zeile steht in `online-material/requirements.txt` und in `.github/workflows/tests.yml` von
  `classroom_frontend`.
