// Fertiger Auswahldialog für Anwendungen ohne eigenes Dialoggerüst (Classroom). Liste,
// Filter, Einstellungen und Einfügen sind dieselben wie in der Material-UI.
import { createShortcutController } from "./shortcuts.js";

const MARKUP = `
  <div class="bausteine-kopf"><strong>Bausteine</strong><button type="button" data-schliessen>Schließen</button></div>
  <div class="shortcuts-body">
    <input type="search" aria-label="Baustein suchen" placeholder="Baustein suchen: Antwortkasten, Rechengitter …" autocomplete="off">
    <div class="filter-chips" aria-label="Filter"></div>
    <div class="shortcuts-list"></div>
  </div>`;

const escapeHtml = value => String(value).replace(/[&<>"']/g, char =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]);

// `dialog` ist ein leeres <dialog>-Element der Anwendung.
export function bausteinAuswahl(dialog, { insertTemplate, insertText, focusEditor }) {
  dialog.innerHTML = MARKUP;
  const search = dialog.querySelector("input");
  const controller = createShortcutController({
    state: { course: { kursMode: false }, shortcutFilter: "alle" },
    elements: {
      shortcutsModal: dialog,
      shortcutsSearch: search,
      shortcutsChips: dialog.querySelector(".filter-chips"),
      shortcutsList: dialog.querySelector(".shortcuts-list")
    },
    escapeHtml,
    normalizeSearch: value => value.toLowerCase(),
    openModal: (modal, focus) => {
      if (!modal.open) modal.showModal();
      focus?.focus();
    },
    closeModal: modal => { if (modal.open) modal.close(); },
    insertTemplate,
    insertText,
    focusEditor,
    scheduleAutoUpdate: () => {}
  });
  search.addEventListener("input", controller.renderShortcutsList);
  // Auch Escape räumt einen offenen Einstellungsdialog ab.
  dialog.addEventListener("close", () => { if (!dialog.open) controller.closeShortcutsModal(); });
  dialog.querySelector("[data-schliessen]").addEventListener("click", controller.closeShortcutsModal);
  return { oeffnen: controller.openShortcutsModal, waehlen: controller.openShortcutFromEditor };
}
