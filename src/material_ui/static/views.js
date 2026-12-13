// Ansichts-Registry: Rail-Knöpfe und Ansichtswechsel unter einem Dach.
// Kernansichten adoptieren ihre vorhandenen Knöpfe aus index.html;
// Plugin-Ansichten bekommen Knopf und eigenes <section> erzeugt.

export const ACTIVE_VIEW_KEY = "material-ui:active-view";
// Reihenfolge und Sichtbarkeit der Rail-Tabs (persistiert als { order: [...], hidden: [...] }).
export const RAIL_LAYOUT_KEY = "material-ui:rail-layout";

export function loadActiveViewPreference() {
  try {
    return localStorage.getItem(ACTIVE_VIEW_KEY) || "";
  } catch {
    return "";
  }
}

export function loadRailLayoutPreference() {
  try {
    const value = JSON.parse(localStorage.getItem(RAIL_LAYOUT_KEY) || "null");
    if (value && typeof value === "object") {
      const order = Array.isArray(value.order) ? value.order.filter((id) => typeof id === "string") : [];
      const hidden = Array.isArray(value.hidden) ? value.hidden.filter((id) => typeof id === "string") : [];
      return { order, hidden };
    }
  } catch {
    // Ohne lesbare Präferenz startet die Rail in Registrierungsreihenfolge, alles sichtbar.
  }
  return { order: [], hidden: [] };
}

function escapeAttr(value) {
  return String(value).replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function iconSvg(name) {
  return `<svg class="icon" aria-hidden="true" focusable="false"><use href="/static/icons.svg#${name}"></use></svg>`;
}

// Kurzbeschriftung unter dem Rail-Icon, ausfuehrlicher Titel im Kopf des Index, Gruppe fuer die Trennlinien.
const VIEW_LABELS = {
  folder: { label: "Ordner", heading: "Ordner und Dateien", group: "material" },
  tagTree: { label: "Material", heading: "Material finden", group: "material" },
  units: { label: "Einheiten", heading: "Unterrichtseinheiten", group: "planung" },
  heute: { label: "Heute", heading: "Heute", group: "planung" },
  agenda: { label: "Agenda", heading: "Agenda", group: "planung" },
  kurse: { label: "Kurse", heading: "Kurse", group: "kurse" },
  "kurse-sync": { label: "Sync", heading: "Kurs-Sync", group: "kurse" },
  wissen: { label: "Wissen", heading: "Wissen", group: "wissen" },
};

function shortLabel(view) {
  if (view.label) return view.label;
  if (VIEW_LABELS[view.id]) return VIEW_LABELS[view.id].label;
  const word = String(view.title || view.id).split(/\s+/)[0];
  return word.length > 9 ? `${word.slice(0, 8)}…` : word;
}

function buttonHtml(view) {
  const href = view.iconHref || `/static/icons.svg#${view.icon}`;
  return `<svg class="icon" aria-hidden="true" focusable="false"><use href="${escapeAttr(href)}"></use></svg><span class="rail-label">${escapeAttr(shortLabel(view))}</span>`;
}

export function createViewRegistry({ state, rail, sections, onLeaveActive, saveActiveView = () => {} }) {
  const views = new Map();
  const aliases = new Map(); // frühere View-IDs (gespeicherte Auswahl) -> aktuelle ID
  // Rail-Layout: Reihenfolge aller Tabs und ausgeblendete Tabs (unten in der Rail
  // als halb grosse Symbole erreichbar, im „Mehr“-Bereich wieder einblendbar).
  const layoutPreference = loadRailLayoutPreference();
  const railOrder = [...layoutPreference.order];
  const hiddenIds = new Set(layoutPreference.hidden);
  let railFooter = null;
  let railMiniGrid = null;
  let railMoreToggle = null;
  let railMorePanel = null;

  function orderedViews() {
    return railOrder.filter((id) => views.has(id)).map((id) => views.get(id));
  }

  function persistRailLayout() {
    try {
      localStorage.setItem(RAIL_LAYOUT_KEY, JSON.stringify({ order: railOrder, hidden: [...hiddenIds] }));
    } catch {
      // Ohne Persistenz gilt die Wahl nur für diese Sitzung.
    }
  }

  function groupOf(view) {
    return view.group || VIEW_LABELS[view.id]?.group || view.id;
  }

  function syncRail() {
    for (const view of views.values()) {
      view.button?.classList.toggle("active", view.id === state.navigationView);
      view.button?.setAttribute("aria-pressed", String(view.id === state.navigationView));
    }
    // Index-Kopf nennt die aktive Ansicht; Trennlinien gliedern die Rail in Gruppen.
    const active = views.get(state.navigationView);
    const heading = rail?.closest(".workspace-index")?.querySelector("#indexTitle");
    if (heading && active) heading.textContent = active.heading || VIEW_LABELS[active.id]?.heading || active.title || "Index";
    const byButton = new Map([...views.values()].filter(view => view.button).map(view => [view.button, view]));
    let previousGroup = null;
    for (const button of rail?.querySelectorAll(".index-rail-button") || []) {
      const view = byButton.get(button);
      // Knoepfe ohne Ansicht (etwa der Aufklapp-Knopf der eingeklappten Rail)
      // gliedern die Gruppen nicht mit und unterbrechen sie nicht.
      if (!view) continue;
      const group = groupOf(view);
      button.classList.toggle("rail-group-start", previousGroup !== null && group !== previousGroup);
      previousGroup = group;
    }
  }

  function ensureRailFooter() {
    if (railFooter || !rail) return;
    railFooter = document.createElement("div");
    railFooter.className = "rail-footer";
    railMiniGrid = document.createElement("div");
    railMiniGrid.className = "rail-mini-grid";
    railMiniGrid.setAttribute("role", "group");
    railMiniGrid.setAttribute("aria-label", "Ausgeblendete Ansichten");
    railMiniGrid.addEventListener("click", (event) => {
      const mini = event.target.closest("[data-rail-mini]");
      if (mini) void switchTo(mini.dataset.railMini);
    });
    railMoreToggle = document.createElement("button");
    railMoreToggle.type = "button";
    railMoreToggle.id = "railMoreToggle";
    railMoreToggle.className = "index-rail-button rail-more-toggle";
    railMoreToggle.setAttribute("aria-haspopup", "true");
    railMoreToggle.setAttribute("aria-expanded", "false");
    railMoreToggle.setAttribute("aria-controls", "railMorePanel");
    railMoreToggle.title = "Reihenfolge und Sichtbarkeit der Tabs ändern";
    railMoreToggle.setAttribute("aria-label", "Reihenfolge und Sichtbarkeit der Tabs ändern");
    railMoreToggle.innerHTML = `${iconSvg("dots")}<span class="rail-label">Mehr</span>`;
    railMoreToggle.addEventListener("click", () => toggleRailMore());
    railMorePanel = document.createElement("div");
    railMorePanel.className = "rail-more-panel";
    railMorePanel.id = "railMorePanel";
    railMorePanel.setAttribute("role", "group");
    railMorePanel.setAttribute("aria-label", "Reihenfolge und Sichtbarkeit der Tabs");
    railMorePanel.hidden = true;
    railMorePanel.addEventListener("click", (event) => {
      const button = event.target.closest("[data-rail-action]");
      if (!button) return;
      const id = button.dataset.railId;
      if (button.dataset.railAction === "up") moveRailView(id, -1);
      else if (button.dataset.railAction === "down") moveRailView(id, 1);
      else if (button.dataset.railAction === "toggle-hidden") toggleRailViewHidden(id);
    });
    railFooter.append(railMiniGrid, railMoreToggle);
    rail.appendChild(railFooter);
    // Das Panel hängt am body, damit es weder von der Rail noch von der
    // Index-Leiste (overflow: hidden) abgeschnitten wird.
    document.body.append(railMorePanel);
    document.addEventListener("pointerdown", (event) => {
      if (railMorePanel && !railMorePanel.hidden && !railMorePanel.contains(event.target) && !railMoreToggle.contains(event.target)) closeRailMore();
    });
    document.addEventListener("keydown", (event) => {
      if (event.key !== "Escape" || !railMorePanel || railMorePanel.hidden) return;
      closeRailMore();
      railMoreToggle.focus();
      event.preventDefault();
    });
    window.addEventListener("resize", closeRailMore);
    rail.addEventListener("scroll", closeRailMore);
  }

  function toggleRailMore() {
    if (!railMorePanel) return;
    const open = railMorePanel.hidden;
    if (open) {
      renderRailMorePanel();
      railMorePanel.hidden = false;
      const bounds = railMorePanel.getBoundingClientRect();
      const anchor = railMoreToggle.getBoundingClientRect();
      railMorePanel.style.left = `${Math.max(8, Math.min(anchor.left, window.innerWidth - bounds.width - 8))}px`;
      railMorePanel.style.top = `${Math.max(8, Math.min(anchor.top - bounds.height - 6, window.innerHeight - bounds.height - 8))}px`;
    } else {
      railMorePanel.hidden = true;
    }
    railMoreToggle.setAttribute("aria-expanded", String(open));
  }

  function closeRailMore() {
    if (!railMorePanel) return;
    railMorePanel.hidden = true;
    railMoreToggle?.setAttribute("aria-expanded", "false");
  }

  function renderRailMorePanel() {
    const ordered = orderedViews();
    railMorePanel.innerHTML = ordered.map((view, index) => {
      const isHidden = hiddenIds.has(view.id);
      const isActive = view.id === state.navigationView;
      const title = view.title || view.id;
      const hideTitle = isActive
        ? `${title}: aktive Ansicht bleibt eingeblendet`
        : isHidden ? `${title} einblenden` : `${title} ausblenden`;
      return `<div class="rail-more-row${isHidden ? " row-hidden" : ""}">`
        + `<span class="rail-more-label" title="${escapeAttr(title)}">${escapeAttr(shortLabel(view))}</span>`
        + `<button type="button" data-rail-action="up" data-rail-id="${escapeAttr(view.id)}" title="Nach oben" aria-label="${escapeAttr(title)} nach oben"${index === 0 ? " disabled" : ""}>${iconSvg("chevron-up")}</button>`
        + `<button type="button" data-rail-action="down" data-rail-id="${escapeAttr(view.id)}" title="Nach unten" aria-label="${escapeAttr(title)} nach unten"${index === ordered.length - 1 ? " disabled" : ""}>${iconSvg("chevron-down")}</button>`
        + `<button type="button" data-rail-action="toggle-hidden" data-rail-id="${escapeAttr(view.id)}" title="${escapeAttr(hideTitle)}" aria-label="${escapeAttr(hideTitle)}" aria-pressed="${isHidden}"${isActive ? " disabled" : ""}>${iconSvg(isHidden ? "eye-off" : "eye")}</button>`
        + `</div>`;
    }).join("");
  }

  function renderRailFooter() {
    if (!railFooter) return;
    const hiddenViews = orderedViews().filter((view) => hiddenIds.has(view.id));
    railMiniGrid.hidden = hiddenViews.length === 0;
    railMiniGrid.innerHTML = hiddenViews.map((view) => {
      const href = view.iconHref || `/static/icons.svg#${view.icon}`;
      const title = view.title || view.id;
      return `<button type="button" class="index-rail-button rail-mini" data-rail-mini="${escapeAttr(view.id)}" title="${escapeAttr(title)}" aria-label="${escapeAttr(title)}">`
        + `<svg class="icon" aria-hidden="true" focusable="false"><use href="${escapeAttr(href)}"></use></svg></button>`;
    }).join("");
    if (!railMorePanel.hidden) renderRailMorePanel();
  }

  function moveRailView(id, delta) {
    const index = railOrder.indexOf(id);
    const target = index + delta;
    if (index === -1 || target < 0 || target >= railOrder.length) return;
    const [entry] = railOrder.splice(index, 1);
    railOrder.splice(target, 0, entry);
    persistRailLayout();
    applyRailLayout();
  }

  function toggleRailViewHidden(id) {
    if (id === state.navigationView) return; // Die aktive Ansicht bleibt als Tab sichtbar.
    if (hiddenIds.has(id)) hiddenIds.delete(id);
    else hiddenIds.add(id);
    persistRailLayout();
    applyRailLayout();
  }

  // Wendet gespeicherte Reihenfolge/Sichtbarkeit an: Knöpfe umordnen, ausgeblendete
  // Tabs verstecken und den unteren Bereich (halb grosse Symbole + „Mehr“) rendern.
  function applyRailLayout() {
    if (rail) {
      const ordered = orderedViews();
      // Fokus vor dem DOM-Umsortieren merken: appendChild und display:none
      // setzen den Fokus eines betroffenen Knopfs sonst sofort auf body zurueck.
      const focused = ordered.find((view) => view.button?.contains(document.activeElement));
      ensureRailFooter();
      for (const view of ordered) if (view.button) rail.appendChild(view.button);
      if (railFooter) rail.appendChild(railFooter);
      const expand = rail.querySelector(":scope > #expandIndex");
      if (expand) rail.appendChild(expand);
      // Mini-Symbole zuerst rendern, damit der Fokus beim Ausblenden dorthin wandern kann.
      renderRailFooter();
      for (const view of ordered) {
        if (!view.button) continue;
        const wasHidden = view.button.hidden;
        view.button.hidden = hiddenIds.has(view.id);
        // Wird der fokussierte Knopf ausgeblendet, wandert der Fokus auf das
        // halb grosse Symbol unten (sonst landet er auf dem body).
        if (view === focused && !wasHidden && view.button.hidden) {
          const mini = railMiniGrid?.querySelector(`[data-rail-mini="${CSS.escape(view.id)}"]`);
          (mini || railMoreToggle)?.focus();
        }
      }
    }
    syncRail();
  }

  function registerView(view) {
    if (!view?.id || views.has(view.id)) return views.get(view.id) || null;
    const handle = { ...view };
    if (!railOrder.includes(handle.id)) railOrder.push(handle.id);
    if (!handle.button) {
      handle.button = document.createElement("button");
      handle.button.type = "button";
      handle.button.id = `viewButton-${view.id}`;
      handle.button.className = "index-rail-button";
      handle.button.title = view.title || view.id;
      handle.button.setAttribute("aria-label", view.title || view.id);
      handle.button.innerHTML = buttonHtml(handle);
      handle.button.addEventListener("click", () => { switchTo(handle.id); });
      rail?.appendChild(handle.button);
    } else {
      handle.button.addEventListener("click", () => { switchTo(handle.id); });
    }
    if (handle.mount && !handle.section) {
      handle.section = document.createElement("section");
      handle.section.id = `viewSection-${handle.id}`;
      handle.section.className = "plugin-view";
      handle.section.hidden = state.navigationView !== handle.id;
      handle.section.setAttribute("aria-label", view.title || view.id);
      sections?.appendChild(handle.section);
    }
    views.set(handle.id, handle);
    for (const alias of view.aliases || []) aliases.set(alias, handle.id);
    applyRailLayout();
    return handle;
  }

  async function switchTo(id, { persistChoice = true, skipGuard = false, skipPreparation = false } = {}) {
    const view = views.get(id);
    if (!view) return false;
    // Der Wächter läuft vor dem Gleichheitsvergleich: Auch ein Klick auf die
    // bereits aktive Ansicht verlässt einen offenen Kursmodus (bisheriges Verhalten).
    // skipGuard überspringt ihn für das initiale Nachziehen gespeicherter
    // Plugin-Ansichten beim Start (kein Benutzerwechsel).
    if (onLeaveActive && !skipGuard && !(await onLeaveActive())) return false;
    if (state.navigationView === id) return true;
    // Prepare data while the previous view remains visible.
    if (view.section && !view.mounted) {
      view.mounted = true;
      view.mount?.(view.section);
    }
    if (!skipPreparation) await view.onPrepare?.();
    const previous = views.get(state.navigationView);
    if (previous) {
      previous.onDeactivate?.();
      if (previous.section) previous.section.hidden = true;
    }
    state.navigationView = id;
    syncRail();
    // Persistieren, bevor die Aktivierung läuft: onActivate darf awaiten, ohne dass
    // die gespeicherte Ansicht des Wechsels hinten nachhaengt.
    if (persistChoice) saveActiveView(id, previous?.id);
    if (view.section) {
      view.section.hidden = false;
      if (!view.mounted) {
        view.mounted = true;
        view.mount?.(view.section);
      }
    }
    await view.onActivate?.();
    return true;
  }

  // Ansicht einhängen und Daten laden, ohne sie zu aktivieren (z. B. wenn Heute die Einheitenauswahl braucht).
  async function prepare(id) {
    const view = views.get(id);
    if (!view) return false;
    if (view.section && !view.mounted) { view.mounted = true; view.mount?.(view.section); }
    await view.onPrepare?.();
    return true;
  }

  function activateInitial() {
    applyRailLayout();
    return views.get(state.navigationView);
  }

  return {
    registerView,
    switchTo,
    prepare,
    activateInitial,
    applyRailLayout,
    railLayout: () => ({ order: [...railOrder], hidden: [...hiddenIds] }),
    has: (id) => views.has(id),
    // Löst eine gespeicherte oder frühere View-ID (siehe `aliases` der Ansicht) auf.
    resolve: (id) => (views.has(id) ? id : aliases.get(id) || id),
    view: (id) => views.get(id),
    // Menüartige Ansichten sind Plugin-Ansichten ohne replacesWorkspace (z. B. „Drucker“):
    // Sie sitzen in der Seitenleiste, werden nicht persistiert und lassen sich wegklicken.
    // Kernansichten (VIEW_LABELS) und Voll-Ansichten (replacesWorkspace, z. B. Schulbuchregal)
    // bleiben persistent (siehe app.js und plugins/loader.js).
    isMenuView: (id) => !Object.hasOwn(VIEW_LABELS, id) && !views.get(id)?.replacesWorkspace,
    // Ansichten mit `replacesWorkspace` besetzen die Arbeitsfläche selbst; der Kern
    // hält dann den Dokumentpfad aus der Adresse heraus, bis die Ansicht verlassen wird.
    replacesWorkspace: (id) => Boolean(views.get(id)?.replacesWorkspace),
    activeId: () => state.navigationView,
  };
}
