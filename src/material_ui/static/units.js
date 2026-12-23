import { offlineButton } from './unit-offline.js';
import { renderUnitPlanning, editPlanningMarker, clearUnitPlanningCache, refreshPlanningMarkers, preloadUnitPlanning } from './unit-planning.js';
import { openAssignPicker, openMovePicker, bindUnitDrag } from './unit-assign.js';
import { startPointerDrag } from './pointer-drag.js';
import { escapeHtml as esc, materialIcon, pairMaterialEntries, materialDisplay, normalizeSearch } from './ui-utils.js';

export { mergeUnitData, unitMatchesTags } from "./unit-data.js";
import { createUnitEditor } from "./unit-editor.js";
import { createUnitDates } from './unit-dates.js';
import { materialUseButton, unitPlannedDate } from './unit-material-use.js';
import { createUnitNewForm } from './unit-new-form.js';
import { collectExams, openExamArchive, renderExamArchive } from './unit-exam-archive.js';
import { createUnitThemeDelete } from './unit-theme-delete.js';
import { createUnitAttachForm } from './unit-attach-form.js';
import { createUnitCompletion, hasDoneToggle } from './unit-completion.js';
import { filterMenuHtml, bindFilterMenu, unitGroups, matchesCompletion, matchesSearch, passesFilters, normalizeCompletion, filtersActive, activeFilterChips } from './unit-filters.js';

// Themen normalisieren (Gross-/Kleinschreibung, Whitespace), damit Dropdowns und
// Loeschdialog dasselbe Thema trotz abweichender Schreibweise wiedererkennen.
const normalizeThemeValue = value => normalizeSearch(value).trim().replace(/\s+/g, ' ');

export function registerUnitsView({ views, api, selectDocument, createWorksheet, createNote, deleteMaterial, openWorksheetNote = null, getDocumentPath = () => '', beforeMove = async () => true, onMoved = async () => {} }) {
  const unitActions = new Map(), actionSlots = new Map();
  function mountUnitAction(action, unit, host) {
    const slot = document.createElement('span'); slot.dataset.unitAction = action.id;
    // Slot zuerst einhaengen: Mounts koennen so die Einheiten-Karte im DOM finden.
    host.append(slot);
    try {
      if (action.matches && !action.matches(unit)) return;
      action.mount({ unit, container: slot });
    } catch (error) {
      slot.textContent = `Aktion nicht verfügbar: ${error.message}`;
    }
  }
  function renderUnitActions(unit, container) {
    const host = document.createElement('span');
    container.append(host); actionSlots.set(host, unit);
    for (const action of unitActions.values()) mountUnitAction(action, unit, host);
    if (unit.materialEntries?.some(item => item.worksheet || item.presentation)) {
      container.append(offlineButton(unit, api, () => saving.has(unit.path) || drafts.has(unit.path) || quickDates.has(unit.path)));
    }
    container.append(doneButton(unit));
  }
  function registerAction(action) {
    if (!action?.id || typeof action.mount !== 'function' || unitActions.has(action.id)) throw new Error('Ungültige oder doppelte Einheitenaktion.');
    unitActions.set(action.id, action);
    for (const [host, unit] of actionSlots) {
      if (!host.isConnected) actionSlots.delete(host);
      else mountUnitAction(action, unit, host);
    }
    return () => {
      unitActions.delete(action.id);
      for (const host of actionSlots.keys()) for (const slot of [...host.children]) {
        if (slot.dataset.unitAction === action.id) slot.remove();
      }
    };
  }
  const drafts = new Map();
  const saving = new Set();
  const { doneButton, applyCompletion, completionControls } = createUnitCompletion({ api, getSection: () => section,
    getUnits: () => units, getCompletionFilter: () => completionFilter, saving,
    hasOpenChanges: path => drafts.has(path) || quickDates.has(path), render: () => render() });
  let groupDefaults = [];
  let section, units = [], schoolClass = '', schoolTerm = '', schoolYear = '', showUndated = false, tagFilter = '', completionFilter = '', subjectFilter = '', groupFilter = '', onlyUndated = false, searchFilter = '';
  let searchTimer, pendingFocus = '';
  // Ladefehler bleiben sichtbar, bis ein Reload sie aufloest: render() baut die
  // Sektion neu auf und wuerde eine Meldung in [data-status] sonst verlieren.
  let loadErrors = [];
  let movingMaterial = false;
  let draftKey = '';
  const justCreated = new Set();
  let newUnitDraft = null;
  let examArchiveUnits, examArchive;
  const examArchiveStates = new Map();
  function getExamArchive() {
    if (examArchiveUnits !== units) {
      examArchive = collectExams(units);
      examArchiveUnits = units;
    }
    return examArchive;
  }
  const examNavigation = {
    openDocument: selectDocument,
    openUnit: path => document.dispatchEvent(new CustomEvent('material-ui:open-unit', { detail: path })),
    typeIcon,
    getState: key => examArchiveStates.get(key),
    saveState: (key, state) => {
      examArchiveStates.set(key, state);
      persistWorkspace();
    },
  };
  let attachDraft = null;
  let pendingPlanning = null, refreshPlanning;
  const cardDetails = new WeakMap();
  let workspaceKey = '', active = false, skipCapture = true, scrollTimer;
  let selectedUnitPath = '', lastDocumentPath = '', pendingRevealPath = '';
  let navigationTarget = '';
  const expanded = new Map(), scrollPositions = new Map(), quickDates = new Map(), savingDates = new Set();
  function persistWorkspace() {
    if (!workspaceKey) return;
    try {
      sessionStorage.setItem(workspaceKey, JSON.stringify({ schoolClass, schoolTerm, schoolYear, showUndated, tagFilter, completionFilter, subjectFilter, groupFilter, onlyUndated, searchFilter,
        newUnitDraft, attachDraft, selectedUnitPath, lastDocumentPath, pendingRevealPath, expanded: [...expanded], scrollPositions: [...scrollPositions],
        quickDates: [...quickDates], examArchiveStates: [...examArchiveStates] }));
    } catch { /* In-memory drafts still survive view changes if storage is unavailable. */ }
  }
  const filterState = () => ({ schoolYear, tagFilter, completionFilter, subjectFilter, groupFilter, onlyUndated, searchFilter });
  // Filter gelten pro Auswahl: ein Klassenwechsel behaelt nur das Schuljahr,
  // „Filter zurücksetzen“ leert auch das.
  function resetFilters({ keepYear = true } = {}) {
    if (!keepYear) schoolYear = '';
    subjectFilter = ''; groupFilter = ''; tagFilter = ''; completionFilter = ''; onlyUndated = false; searchFilter = '';
  }
  function clearFilter(key) {
    if (key === 'schoolYear') schoolYear = '';
    else if (key === 'subject') subjectFilter = '';
    else if (key === 'group') groupFilter = '';
    else if (key === 'tag') tagFilter = '';
    else if (key === 'completion') completionFilter = '';
    else if (key === 'onlyUndated') onlyUndated = false;
    else if (key === 'search') searchFilter = '';
  }
  // Fokus nach einem Filterwechsel zurückgeben: render() ersetzt die ganze
  // Sektion, sonst landet der Fokus auf dem Body.
  function renderFocused(selector) { pendingFocus = selector; render(); }
  function captureView() {
    if (!active || skipCapture || !section) return;
    for (const details of section.querySelectorAll('details[data-state-key]')) expanded.set(details.dataset.stateKey, details.open);
    if (section.dataset.positionKey) scrollPositions.set(section.dataset.positionKey, section.scrollTop);
  }
  function watchDetails(details, key, defaultOpen = false) {
    details.dataset.stateKey = key;
    details.open = expanded.get(key) ?? defaultOpen;
    details.addEventListener('toggle', () => {
      if (!details.isConnected) return;
      expanded.set(key, details.open); persistWorkspace();
    });
  }
  function bindMenu(selector) {
    const menu = section.querySelector(selector);
    menu.querySelectorAll('button').forEach(button => button.addEventListener('click', () => { menu.open = false; }));
  }
  function persistDrafts() {
    persistWorkspace();
    try { sessionStorage.setItem(draftKey, JSON.stringify([...drafts])); } catch { /* Memory drafts still survive view changes. */ }
  }
  function displayedUnits() {
    const merged = new Map(units.map(unit => [unit.path, unit]));
    for (const [path, draft] of [...drafts, ...quickDates]) if (!merged.has(path)) merged.set(path, draft.unit);
    return [...merged.values()];
  }
  const labelDate = value => value.split('-').reverse().join('.');
  const year = value => {
    const [y, m] = value.split('-').map(Number);
    return `${m >= 8 ? y : y - 1}/${m >= 8 ? y + 1 : y}`;
  };
  const currentYear = () => year(new Date().toLocaleDateString('sv-SE'));
  // Q1/Q3: August–January; Q2/Q4: February–July.
  const term = date => { const month = Number(date.slice(5, 7)); return month >= 2 && month <= 7 ? '2' : '1'; };
  function unitTerm(unit) {
    if (!['klasse-12', 'klasse-13'].includes(unit.klasse)) return '';
    const dates = (unit.data.einsatz || []).map(use => use.datum).sort();
    return term(dates.find(date => year(date) === (schoolYear || currentYear())) || dates[0]
      || new Date().toLocaleDateString('sv-SE'));
  }
  const uses = unit => (unit.data.einsatz || []).filter(use => (!schoolYear || year(use.datum) === schoolYear)
    && (!schoolTerm || term(use.datum) === schoolTerm));
  function classChoices(allUnits) {
    const choices = new Map();
    const referenceYear = schoolYear || currentYear();
    for (const unit of allUnits) {
      const grade = Number(unit.klasse.replace('klasse-', ''));
      const dates = (unit.data.einsatz || []).filter(use => year(use.datum) === referenceYear);
      const editing = showUndated || drafts.has(unit.path) || quickDates.has(unit.path) || justCreated.has(unit.path) || pendingRevealPath === unit.path;
      if (!dates.length && !unit.data.datumsneutral && !editing) continue;
      const terms = grade >= 12 && grade <= 13 ? (editing || unit.data.datumsneutral ? ['1', '2'] : [...new Set(dates.map(use => term(use.datum)))]) : [''];
      for (const half of terms) {
        const label = grade === 11 ? 'E' : half ? `Q${(grade - 12) * 2 + Number(half)}` : String(grade);
        const key = `${unit.klasse}:${half}`;
        choices.set(key, { key, grade, schoolClass: unit.klasse, half, label });
      }
    }
    return [...choices.values()].sort((a, b) => a.grade - b.grade || a.half.localeCompare(b.half));
  }
  // Der Termin steht als eigene Spalte vor der Einheit: Tag fett, Jahr klein
  // darunter, damit die Spalte auch ohne Schuljahresfilter schmal bleibt.
  const dateSummary = unit => {
    const dates = [...new Set(uses(unit).map(use => use.datum))].sort();
    if (!dates.length) return '';
    const label = value => (schoolYear ? labelDate(value).slice(0, 5)
      : `${labelDate(value).slice(0, 6)}<small class="unit-date-year">${esc(value.slice(0, 4))}</small>`);
    const more = dates.length > 1
      ? `<small class="unit-dates-more" title="${esc(dates.map(labelDate).join(' · '))}">+${dates.length - 1}</small>`
      : '';
    return `<time datetime="${esc(dates[0])}" title="${labelDate(dates[0])}">${label(dates[0])}</time>${more}`;
  };
  // Die Farbe haengt stabil am Themennamen: gleiche Themen haben ueberall dieselbe
  // Farbe. Jedes Segment der Themenfolge wird ein Badge, damit eine Einheit mit
  // zwei Themen ohne Ueberschrift erkennbar bleibt. Der feste Startwert des Hashes
  // verteilt die ueblichen Themen auf deutlich unterscheidbare Farbtoene.
  const TOPIC_HASH_SEED = 74;
  const topicHue = part => {
    let hash = TOPIC_HASH_SEED;
    for (const char of normalizeSearch(part)) hash = Math.imul(hash ^ char.codePointAt(0), 0x01000193);
    return Math.floor((Math.abs(hash) % 360) / 10) * 10;
  };
  // Zwei Badges einer Karte sollen unterscheidbar bleiben: liegt der Ton eines
  // Segments zu nah an einem schon vergebenen, rueckt es um 90 Grad weiter.
  const topicBadgeHues = parts => {
    const hues = [];
    for (const part of parts) {
      let hue = topicHue(part);
      for (let guard = 0; guard < 4 && hues.some(used => Math.min(Math.abs(used - hue), 360 - Math.abs(used - hue)) < 40); guard++) {
        hue = (hue + 90) % 360;
      }
      hues.push(hue);
    }
    return hues;
  };
  const topicBadges = unit => {
    const parts = (unit.data.thema || '').split('/').map(part => part.trim()).filter(Boolean);
    const hues = topicBadgeHues(parts);
    return parts.map((part, index) => `<span class="unit-badge" style="--topic-hue:${hues[index]}">${esc(part)}</span>`).join('');
  };
  // Ohne Termin bleibt die Datumsspalte leer; der Hinweis steht neben dem Titel,
  // damit die Spalte auch im schmalen Fenster nicht den Titel verdraengt.
  const undatedLabel = unit => (uses(unit).length ? ''
    : `<small class="unit-date-none">${unit.data.datumsneutral ? 'wiederkehrend' : 'Ohne Datum'}</small>`);
  const firstDate = unit => uses(unit).map(use => use.datum).sort()[0] || '9999';
  function typeIcon(type) {
    return `<svg class="icon" aria-hidden="true" focusable="false"><use href="/static/icons.svg#${type}"></use></svg>`;
  }
  function markSelection() {
    if (!section) return;
    const documentPath = getDocumentPath();
    for (const card of section.querySelectorAll('.unit-card')) {
      markCardSelection(card, documentPath);
    }
  }
  function markCardSelection(card, documentPath = getDocumentPath()) {
    const selected = card.dataset.unitPath === selectedUnitPath;
    card.classList.toggle('unit-selected', selected);
    const summary = card.querySelector(':scope > summary');
    if (selected) summary.setAttribute('aria-current', 'location'); else summary.removeAttribute('aria-current');
    for (const link of card.querySelectorAll('.unit-material-link')) {
      if (selected && link.dataset.documentPath === documentPath) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    }
  }
  function mountCardDetails(card) {
    const mount = cardDetails.get(card);
    if (!mount) return;
    cardDetails.delete(card);
    mount();
    markCardSelection(card);
  }
  function selectUnit(path, reveal = false, documentPath = '') {
    selectedUnitPath = path; markSelection(); persistWorkspace();
    if (!active || (!reveal && !documentPath)) return;
    const card = [...section.querySelectorAll('.unit-card')].find(card => card.dataset.unitPath === path);
    if (!card) return;
    if (reveal) card.open = true;
    if (card.open) mountCardDetails(card);
    const practice = card.querySelector('.unit-online-practice');
    if (documentPath && practice?.querySelector(`[data-document-path="${CSS.escape(documentPath)}"]`)) {
      practice.open = true;
    }
    if (reveal) card.querySelector(':scope > summary').scrollIntoView({ block: 'nearest' });
  }
  function unitForDocument(path) {
    const selected = displayedUnits().find(unit => unit.path === selectedUnitPath);
    if (selected?.materialEntries?.some(entry => entry.sourcePath === path && !entry.missing)) return selected;
    const candidates = displayedUnits().filter(unit => path.startsWith(`${unit.path}/`)).sort((a, b) => b.path.length - a.path.length);
    return candidates.find(unit => section?.querySelector(`[data-unit-path="${CSS.escape(unit.path)}"]`)) || candidates[0];
  }
  function documentOpened(path) {
    const changed = path !== lastDocumentPath;
    lastDocumentPath = path;
    if (!path) { pendingRevealPath = ''; selectUnit(''); return; }
    if (!changed && displayedUnits().some(unit => unit.path === selectedUnitPath)) { markSelection(); return; }
    const owner = unitForDocument(path);
    if (!owner) return;
    const visibleCard = [...(section?.querySelectorAll('.unit-card') || [])]
      .find(card => card.dataset.unitPath === owner.path);
    if (visibleCard) {
      const reveal = selectedUnitPath !== owner.path || !visibleCard.open;
      pendingRevealPath = active ? '' : owner.path;
      selectUnit(owner.path, reveal, path);
      return;
    }
    selectedUnitPath = owner.path;
    if (changed) {
      pendingRevealPath = owner.path;
      schoolClass = owner.klasse; schoolTerm = unitTerm(owner);
      if (schoolYear && !uses(owner).length && !owner.data.datumsneutral) schoolYear = '';
      if (!passesFilters(owner, { tagFilter, completionFilter: '' })) tagFilter = '';
      if (!matchesCompletion(owner, completionFilter)) completionFilter = '';
      if (!matchesSearch(owner, searchFilter)) searchFilter = '';
      if (subjectFilter && owner.fach !== subjectFilter) subjectFilter = '';
      if (!passesFilters(owner, { groupFilter, onlyUndated, groupDefaults, schoolYear })) { groupFilter = ''; onlyUndated = false; }
      if (active) { render(); pendingRevealPath = ''; }
    }
    selectUnit(owner.path, changed, path);
  }
  function existingDateRows(unit) {
    return (unit.data.einsatz || []).map((use, index) => ({ index, datum: use.datum }))
      .filter(row => (!schoolYear || year(row.datum) === schoolYear) && (!schoolTerm || term(row.datum) === schoolTerm));
  }
  async function moveMaterial(material, unit) {
    if (movingMaterial || material.path === `${unit.path}/${material.path.split('/').pop()}`) return;
    movingMaterial = true;
    try {
      if (drafts.has(material.unit) || drafts.has(unit.path) || quickDates.has(material.unit) || quickDates.has(unit.path))
        throw new Error('Bitte zuerst die Änderungen der beteiligten Einheiten speichern.');
      if (!(await beforeMove(material.path))) return;
      const result = await api('/api/file/move', { method: 'POST', body: JSON.stringify({ path: material.path, destination: unit.path }) });
      expanded.set(`unit:${unit.path}`, true);
      await onMoved(material.path, result);
      await load(); selectUnit(unit.path, true);
      section.querySelector('[data-status]').textContent = `Material nach „${unit.data.titel}“ verschoben.`;
    } catch (error) { section.querySelector('[data-status]').textContent = error.message; }
    finally { movingMaterial = false; }
  }
  // Ein delegiertes Handlerpaar fuer alle Material-Links statt eigener Listener pro Link;
  // section bleibt bei Rebuilds erhalten, die Karten darunter nicht.
  let suppressMaterialClick = false;
  function bindMaterialDelegation() {
    section.addEventListener('pointerdown', event => {
      const anchor = event.target.closest('a.unit-material-link');
      if (!anchor || anchor.hasAttribute('data-linked-material') || event.button !== 0 || movingMaterial || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      const unitPath = anchor.closest('.unit-card')?.dataset.unitPath;
      const clearTargets = () => section.querySelectorAll('.unit-drop-target').forEach(card => card.classList.remove('unit-drop-target'));
      const targetAt = event => document.elementFromPoint(event.clientX, event.clientY)?.closest('.unit-card');
      // Die Geste gehört ab hier uns, bevor der Browser Link-/Bild-Ziehen oder Textauswahl starten kann.
      startPointerDrag({
        event, handle: anchor,
        onStart: () => { suppressMaterialClick = true; anchor.classList.add('unit-material-dragging'); },
        onMove: moveEvent => {
          clearTargets();
          const card = targetAt(moveEvent);
          if (card && card.dataset.unitPath !== unitPath) card.classList.add('unit-drop-target');
        },
        onDrop: upEvent => {
          const target = targetAt(upEvent);
          const destination = units.find(item => item.path === target?.dataset.unitPath);
          if (destination && destination.path !== unitPath) moveMaterial({ path: anchor.dataset.documentPath, unit: unitPath }, destination);
        },
        onEnd: () => {
          anchor.classList.remove('unit-material-dragging'); clearTargets();
          setTimeout(() => { suppressMaterialClick = false; }, 0);
        },
      });
    });
    section.addEventListener('dragstart', event => {
      if (event.target.closest('a.unit-material-link')) event.preventDefault();
    });
    section.addEventListener('click', async event => {
      const anchor = event.target.closest('a.unit-material-link');
      if (!anchor || anchor.hasAttribute('data-original-pdf')) return;
      if (suppressMaterialClick) { event.preventDefault(); return; }
      if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      const path = anchor.dataset.documentPath;
      const unitPath = anchor.closest('.unit-card')?.dataset.unitPath;
      if (unitPath && anchor.hasAttribute('data-linked-material')) selectUnit(unitPath);
      await selectDocument(path);
      if (getDocumentPath() === path && unitPath) selectUnit(unitPath);
    });
  }
  // Tags und Notizen lassen sich ohne den großen Editor direkt auf der Karte bearbeiten:
  // Ein dezenter Stift öffnet ein Inline-Formular, das über dieselbe Speicherroute
  // schreibt wie das Bearbeitungsformular. Die Stift-Klicks laufen delegiert über die
  // Sicht, damit der Stift nach dem Abbrechen einer Eingabe erneut wirkt, ohne dass
  // Listener nach dem Wiedereinsetzen neu gebunden werden müssen.
  function bindInlineEditDelegation() {
    section.addEventListener('click', event => {
      const button = event.target.closest('[data-edit-tags], [data-edit-notes]');
      if (!button || event.button !== 0) return;
      const card = button.closest('.unit-card');
      const unit = units.find(candidate => candidate.path === card?.dataset.unitPath);
      if (!unit) return;
      // Der Notizen-Stift sitzt im summary; ohne preventDefault wuerde das
      // Auf- und Zuklappen der Notizen statt der Bearbeitung ausgeloest.
      event.preventDefault();
      event.stopPropagation();
      if (saving.has(unit.path)) return;
      if (drafts.has(unit.path) || quickDates.has(unit.path)) {
        section.querySelector('[data-status]').textContent = 'Bitte zuerst die offenen Änderungen der Einheit speichern.';
        return;
      }
      if (button.matches('[data-edit-notes]')) editNotesInline(unit, card);
      else editTagsInline(unit, card);
    });
  }
  const parseTags = value => [...new Set(value.split(',').map(tag => tag.trim()).filter(Boolean))];
  function discardInline(unchanged, restore) {
    // Unveränderte Eingaben verschwinden ohne Nachfrage, echte Änderungen nur nach Rückfrage.
    if (!unchanged() && !window.confirm('Ungespeicherte Änderung verwerfen?')) return;
    restore();
  }
  async function saveInline(unit, data, form) {
    const status = form.querySelector('[role=status]');
    const submit = form.querySelector('[type=submit]');
    const cancel = form.querySelector('[data-inline-cancel]');
    submit.disabled = true;
    cancel.disabled = true;
    saving.add(unit.path);
    try {
      await api('/api/units', { method: 'POST', body: JSON.stringify({ path: unit.path, revision: unit.revision, data }) });
      await load();
    } catch (error) {
      submit.disabled = false;
      cancel.disabled = false;
      status.textContent = `${error.message} Deine Eingabe bleibt geöffnet.`;
    } finally {
      saving.delete(unit.path);
    }
  }
  function editTagsInline(unit, card) {
    const row = card.querySelector('[data-tags-row]');
    if (!row || row.querySelector('form')) return;
    const previousHtml = row.innerHTML;
    const restore = () => {
      row.innerHTML = previousHtml;
      row.querySelector('[data-edit-tags]')?.focus();
    };
    const form = document.createElement('form');
    form.className = 'unit-inline-form unit-tags-form';
    form.innerHTML = `<input name="tags" list="unit-tags" value="${esc((unit.data.tags || []).join(', '))}" aria-label="Tags (kommagetrennt)" placeholder="z. B. vertretung, multiplikation">
      <button type="submit" class="unit-edit">Speichern</button><button type="button" class="unit-edit" data-inline-cancel>Abbrechen</button><span role="status" aria-live="polite"></span>`;
    const input = form.elements.tags;
    const unchanged = () => JSON.stringify(parseTags(input.value)) === JSON.stringify(unit.data.tags || []);
    input.addEventListener('keydown', event => { if (event.key === 'Escape') discardInline(unchanged, restore); });
    form.querySelector('[data-inline-cancel]').onclick = () => discardInline(unchanged, restore);
    form.onsubmit = event => { event.preventDefault(); saveInline(unit, { ...unit.data, tags: parseTags(input.value) }, form); };
    row.replaceChildren(form);
    input.focus();
  }
  function editNotesInline(unit, card) {
    const notes = card.querySelector('.unit-notes');
    if (!notes || notes.querySelector('form')) return;
    const text = notes.querySelector('[data-notes-text]');
    if (!text) return;
    notes.open = true;
    const restore = () => {
      form.replaceWith(text);
      notes.querySelector('[data-edit-notes]')?.focus();
    };
    const form = document.createElement('form');
    form.className = 'unit-inline-form';
    form.innerHTML = `<textarea name="kurzbeschreibung" aria-label="Notizen bearbeiten">${esc(unit.data.kurzbeschreibung)}</textarea>
      <button type="submit" class="unit-edit">Speichern</button><button type="button" class="unit-edit" data-inline-cancel>Abbrechen</button><span role="status" aria-live="polite"></span>`;
    const input = form.elements.kurzbeschreibung;
    const unchanged = () => input.value === (unit.data.kurzbeschreibung || '');
    input.addEventListener('keydown', event => { if (event.key === 'Escape') discardInline(unchanged, restore); });
    form.querySelector('[data-inline-cancel]').onclick = () => discardInline(unchanged, restore);
    form.onsubmit = event => { event.preventDefault(); saveInline(unit, { ...unit.data, kurzbeschreibung: input.value }, form); };
    text.replaceWith(form);
    input.focus();
  }
  function renderMaterials(unit, list) {
    const materials = unit.materialEntries || unit.materials.map(path => ({ path, title: path }));
    const entries = unit.data.lernstand ? materials.filter(entry => entry.sourcePath) : materials;
    const rows = pairMaterialEntries(entries);
    const practiceCount = rows.filter(({ entry }) => entry.onlinePractice).length;
    let practiceList;
    if (practiceCount) {
      const practice = document.createElement('details');
      practice.className = 'unit-online-practice';
      practice.innerHTML = `<summary>Online-Übungen <span>(${practiceCount})</span></summary><ul class="unit-materials"></ul>`;
      practiceList = practice.querySelector('ul');
      watchDetails(practice, `${unit.path}:online-practice`);
      list.after(practice);
      list.hidden = practiceCount === rows.length;
    }
    const groups = groupChoices();
    function link(entry, pairedKind = null) {
      const { type, kind, title: label } = materialDisplay(entry);
      const fullType = entry.draft ? `${kind} · Entwurf` : kind;
      const anchor = document.createElement('a');
      const path = entry.sourcePath || `${unit.path}/${entry.path}`;
      anchor.dataset.documentPath = path;
      if (entry.sourcePath) anchor.dataset.linkedMaterial = '';
      anchor.draggable = false;
      anchor.href = `?path=${encodeURIComponent(path)}`;
      if (entry.kind === 'Original-PDF') {
        anchor.dataset.originalPdf = '';
        anchor.href = `/api/pdf?path=${encodeURIComponent(path)}`;
        anchor.target = '_blank';
        anchor.rel = 'noopener';
      }
      anchor.className = pairedKind ? `unit-material-link unit-${pairedKind}-link` : 'unit-material-link';
      const role = entry.onlinePractice ? 'Online-Übung' : fullType;
      anchor.title = `${role}: ${label}\n${entry.path}`;
      anchor.setAttribute('aria-label', `${role}: ${label}`);
      const heading = type === 'mini-worksheet' && !entry.draft ? 'Mini-Arbeitsblatt' : fullType;
      // Der Titel bleibt immer sichtbar (auch wenn er dem Einheitentitel gleicht);
      // nur wenn er nichts ueber den Typ hinaus sagt, entfaellt die zweite Zeile.
      const showTitle = label && normalizeSearch(label).trim() !== normalizeSearch(heading).trim();
      const showKind = !entry.onlinePractice || !showTitle;
      const pairedLabels = { solution: entry.draft ? 'Lösung · Entwurf' : 'Lösung', note: 'Notizen' };
      anchor.innerHTML = typeIcon(type) + (pairedKind
        ? `<span class="unit-${pairedKind}-label">${pairedLabels[pairedKind]}</span>`
        : `<span class="unit-material-text">${showTitle ? `<span class="unit-material-title">${esc(label)}</span>` : ''}${showKind ? `<span class="unit-material-kind">${esc(heading)}</span>` : ''}</span>`);
      return anchor;
    }
    function deleteButton(entry) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'icon-button unit-material-delete';
      button.dataset.deleteMaterial = entry.path;
      button.title = 'Datei löschen';
      button.setAttribute('aria-label', `${entry.title || entry.path} löschen`);
      button.innerHTML = typeIcon('trash');
      button.onclick = () => {
        if (saving.has(unit.path) || drafts.has(unit.path) || quickDates.has(unit.path)) {
          section.querySelector('[data-status]').textContent = 'Bitte zuerst die offenen Änderungen der Einheit speichern.';
          return;
        }
        deleteMaterial(`${unit.path}/${entry.path}`);
      };
      return button;
    }
    function unlinkButton(entry) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'unit-edit';
      button.textContent = 'Verknüpfung entfernen';
      button.setAttribute('aria-label', `Verknüpfung entfernen · ${entry.title}`);
      button.onclick = async () => {
        const status = section.querySelector('[data-status]');
        if (saving.has(unit.path) || drafts.has(unit.path) || quickDates.has(unit.path)) {
          status.textContent = 'Bitte zuerst die offenen Änderungen der Einheit speichern.';
          return;
        }
        saving.add(unit.path);
        button.disabled = true;
        try {
          await api('/api/units/material', { method: 'DELETE', body: JSON.stringify({
            path: unit.path, revision: unit.revision, material: entry.sourcePath,
          }) });
          await load();
        } catch (error) {
          status.textContent = error.message;
        } finally {
          saving.delete(unit.path);
          button.disabled = false;
        }
      };
      return button;
    }
    function noteButton(entry) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'unit-edit unit-material-notes unit-note-action';
      button.dataset.worksheetNote = `${unit.path}/${entry.path}`;
      button.title = 'Neue Notiz anlegen';
      button.setAttribute('aria-label', `Neue Notiz zu ${entry.title || entry.path} anlegen`);
      button.innerHTML = `${typeIcon('plus')}<span>Notiz</span>`;
      button.onclick = () => openWorksheetNote(`${unit.path}/${entry.path}`);
      return button;
    }
    for (const { entry, solutions, notes } of rows) {
      const row = document.createElement('li');
      row.className = 'unit-material-row';
      let useButton = null;
      if (entry.missing) {
        const label = document.createElement('span');
        label.textContent = `Material fehlt · ${entry.title}`;
        row.append(label);
      } else {
        row.append(link(entry));
        if (!entry.draft) useButton = materialUseButton({
          unit, entry, groups, api, load, labelDate, typeIcon,
          plannedDate: unitPlannedDate(unit),
          isBlocked: () => saving.has(unit.path) || drafts.has(unit.path) || quickDates.has(unit.path),
          setBusy: busy => { if (busy) saving.add(unit.path); else saving.delete(unit.path); },
        });
      }
      if (hasDoneToggle(entry)) {
        const label = document.createElement('label');
        label.className = 'unit-toggle';
        const toggle = document.createElement('input'); toggle.type = 'checkbox';
        toggle.checked = entry.fertig === true;
        toggle.disabled = saving.has(unit.path);
        toggle.dataset.worksheetDone = entry.path;
        toggle.setAttribute('aria-label', `${entry.title} fertig`);
        label.append(toggle, ' Fertig'); row.append(label);
        toggle.onchange = async () => {
          const status = section.querySelector('[data-status]');
          if (saving.has(unit.path) || drafts.has(unit.path) || quickDates.has(unit.path)) {
            toggle.checked = entry.fertig === true;
            status.textContent = 'Bitte zuerst die offenen Änderungen der Einheit speichern.';
            return;
          }
          saving.add(unit.path); completionControls(unit.path, true);
          status.textContent = 'Fertig-Status wird gespeichert …';
          try {
            const states = Object.fromEntries(entries.filter(hasDoneToggle).map(item => [item.path, item.fertig === true]));
            states[entry.path] = toggle.checked;
            const saved = await api('/api/units', { method: 'POST', body: JSON.stringify({
              path: unit.path, revision: unit.revision,
              data: { ...unit.data, arbeitsblaetter_fertig: states },
            }) });
            saving.delete(unit.path); applyCompletion(saved);
          } catch (error) {
            toggle.checked = entry.fertig === true; status.textContent = error.message;
          } finally { saving.delete(unit.path); completionControls(unit.path, false); }
        };
      }

      if (entry.sourcePath) row.append(unlinkButton(entry));
      else if (deleteMaterial && !['solution', 'note'].includes(materialIcon(entry))) row.append(deleteButton(entry));
      // Lösung, Notizen und „+ Notiz“ bilden eine zweite, ruhige Zeile unter dem Material.
      const extras = document.createElement('div');
      extras.className = 'unit-material-extras';
      for (const [items, kind] of [[solutions, 'solution'], [notes, 'note']]) {
        for (const item of items) {
          if (item.missing) {
            const label = document.createElement('span');
            label.textContent = `Material fehlt · ${item.title}`;
            extras.append(label);
          } else {
            extras.append(link(item, kind));
          }
          if (item.sourcePath) extras.append(unlinkButton(item));
        }
      }
      if (hasDoneToggle(entry) && entry.worksheet && !notes.length && openWorksheetNote) extras.append(noteButton(entry));
      if (useButton) extras.append(useButton);
      if (extras.childElementCount) row.append(extras);
      (entry.onlinePractice ? practiceList : list).append(row);
    }
    if (!entries.length) list.innerHTML = '<li class="unit-empty">Keine Materialien vorhanden.</li>';
  }
  function renderLernstand(unit, card) {
    const data = unit.data.lernstand;
    if (!data) return;
    const panel = document.createElement('details');
    panel.className = 'unit-lernstand';
    panel.innerHTML = '<summary>Lernstand & Förderung</summary>';
    watchDetails(panel, `${unit.path}:lernstand`, true);
    const status = unit.lernstandStatus || { fehler: [], hinweise: [] };
    for (const text of [...status.fehler, ...status.hinweise]) {
      const note = document.createElement('p'); note.textContent = text; panel.append(note);
    }
    const appendLink = (parent, item, key, label) => {
      if (!item[key]) return;
      const a = document.createElement('a');
      const path = `${unit.path}/${item[key]}`;
      a.href = `?path=${encodeURIComponent(path)}`; a.textContent = label;
      a.addEventListener('click', async event => {
        if (event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        event.preventDefault(); dialog.close(); await selectDocument(path); selectUnit(unit.path);
      });
      parent.append(a, document.createTextNode(' '));
    };
    const tests = document.createElement('ul');
    for (const item of data.materialien.filter(item => item.rolle !== 'foerdermaterial')) {
      const row = document.createElement('li'); row.append(document.createTextNode(`${item.titel || item.id}: `));
      appendLink(row, item, 'quelle', 'Öffnen'); appendLink(row, item, 'loesung', 'Lösung'); tests.append(row);
    }
    panel.append(tests);
    const table = document.createElement('table');
    table.innerHTML = '<caption>Förderwege nach Kompetenz und Stufe</caption><thead><tr><th>Kompetenz</th><th>Stufe</th><th>Materialien</th></tr></thead>';
    const tbody = document.createElement('tbody');
    for (const comp of data.kompetenzen) for (const stage of comp.stufen) {
      const row = document.createElement('tr');
      for (const text of [comp.titel, stage.id.replace('stufe-', 'Stufe ')]) { const cell = document.createElement('td'); cell.textContent = text; row.append(cell); }
      row.title = stage.beschreibung;
      const cell = document.createElement('td');
      for (const item of data.materialien.filter(item => item.kompetenz === comp.id && item.stufe === stage.id)) {
        const line = document.createElement('div'); appendLink(line, item, 'quelle', item.titel || item.id);
        appendLink(line, item, 'loesung', 'Lösung'); cell.append(line);
      }
      row.append(cell); tbody.append(row);
    }
    table.append(tbody); panel.append(table);
    const editButton = document.createElement('button'); editButton.type = 'button'; editButton.textContent = 'Förderzuordnungen bearbeiten';
    const editor = document.createElement('div');
    editButton.onclick = () => {
      if (editor.childElementCount) { editor.replaceChildren(); return; }
      const draft = structuredClone(data);
      const form = document.createElement('form');
      for (const item of draft.materialien) {
        const field = document.createElement('fieldset');
        const legend = document.createElement('legend'); legend.textContent = item.titel || item.id; field.append(legend);
        const toggle = (key, label) => {
          const wrap = document.createElement('label'), input = document.createElement('input');
          input.type = 'checkbox'; input.checked = item[key] === true;
          input.onchange = () => { item[key] = input.checked; };
          wrap.append(input, document.createTextNode(label)); field.append(wrap);
        };
        toggle('online', 'Blatt veröffentlichen');
        if (item.loesung) toggle('loesung_online', 'Lösung zur Veröffentlichung freigeben');
        if (item.rolle === 'foerdermaterial') {
          const select = document.createElement('select'); select.setAttribute('aria-label', `Stufe: ${item.titel || item.id}`);
          const comp = draft.kompetenzen.find(comp => comp.id === item.kompetenz);
          for (const stage of comp.stufen) {
            const option = document.createElement('option'); option.value = stage.id; option.textContent = `${stage.id}: ${stage.beschreibung}`; select.append(option);
          }
          select.value = item.stufe; select.onchange = () => { item.stufe = select.value; }; field.append(select);
        }
        form.append(field);
      }
      for (const task of draft.aufgaben || []) {
        const field = document.createElement('fieldset');
        const legend = document.createElement('legend'); legend.textContent = `${task.diagnose} · Aufgabe ${task.nummer || task.id}`; field.append(legend);
        for (const item of draft.materialien.filter(item => item.rolle === 'foerdermaterial' && item.kompetenz === task.kompetenz)) {
          const wrap = document.createElement('label'), input = document.createElement('input'); input.type = 'checkbox'; input.checked = task.empfehlung.includes(item.id);
          input.onchange = () => { task.empfehlung = input.checked ? [...task.empfehlung, item.id] : task.empfehlung.filter(id => id !== item.id); };
          wrap.append(input, document.createTextNode(item.titel || item.id)); field.append(wrap);
        }
        form.append(field);
      }
      const save = document.createElement('button'); save.type = 'submit'; save.textContent = 'Förderzuordnungen speichern';
      const result = document.createElement('p'); result.setAttribute('role', 'status'); form.append(save, result);
      form.onsubmit = async event => {
        event.preventDefault(); save.disabled = true;
        try {
          if (drafts.has(unit.path)) throw new Error('Bitte zuerst die offenen Änderungen der Einheit speichern.');
          await api('/api/units', { method: 'POST', body: JSON.stringify({ path: unit.path, revision: unit.revision, data: { ...unit.data, lernstand: draft } }) });
          await load();
        } catch (error) { result.textContent = error.message; save.disabled = false; }
      };
      editor.append(form);
    };
    panel.append(editButton, editor);
    // The units navigation is narrow; open the complete matrix in a wide dialog.
    const dialog = document.createElement('dialog'); dialog.className = 'unit-lernstand-dialog';
    const heading = document.createElement('h2'); heading.textContent = `Lernstand & Förderung · ${unit.data.titel}`;
    const close = document.createElement('button'); close.type = 'button'; close.textContent = 'Schließen'; close.onclick = () => dialog.close();
    const toolbar = document.createElement('div'); toolbar.className = 'unit-lernstand-toolbar';
    toolbar.append(editButton);
    renderUnitActions(unit, toolbar);
    dialog.append(close, heading, toolbar);
    for (const child of [...panel.children].slice(1)) dialog.append(child);
    const open = document.createElement('button'); open.type = 'button'; open.textContent = 'Kompetenzen und Förderwege öffnen';
    open.onclick = () => dialog.showModal();
    panel.append(open, dialog);
    const materials = card.querySelector('[data-materials]');
    if (!unit.materialEntries?.some(entry => entry.sourcePath)) materials.hidden = true;
    materials.before(panel);
  }
  function groupChoices(value = '') {
    return [...new Set([...groupDefaults.filter(row => `klasse-${row.grade}` === schoolClass).map(row => row.group),
      ...units.filter(unit => unit.klasse === schoolClass).flatMap(unit => (unit.data.einsatz || []).map(use => use.lerngruppe)), value].filter(Boolean))].sort();
  }
  function groupSelect(value = '') {
    const groups = groupChoices(value);
    return `<select name="lerngruppe"><option value="">Automatisch nach Schuljahr</option>${groups.map(group => `<option value="${esc(group)}" ${group === value ? 'selected' : ''}>${esc(group)}</option>`).join('')}</select>`;
  }
  function renderFilterChips(container, count) {
    container.replaceChildren();
    const chips = activeFilterChips(filterState());
    if (!chips.length) return;
    const counter = document.createElement('span');
    counter.className = 'unit-filter-count';
    counter.setAttribute('role', 'status');
    counter.textContent = `${count} ${count === 1 ? 'Einheit' : 'Einheiten'}`;
    container.append(counter);
    for (const chip of chips) {
      const button = document.createElement('button');
      button.type = 'button'; button.className = 'unit-filter-chip'; button.dataset.filterChip = chip.key;
      button.setAttribute('aria-label', `Filter ${chip.label} entfernen`);
      button.title = `Filter ${chip.label} entfernen`;
      button.textContent = chip.label;
      const cross = document.createElement('span');
      cross.setAttribute('aria-hidden', 'true'); cross.textContent = '×';
      button.append(' ', cross);
      button.onclick = () => { clearFilter(chip.key); renderFocused(chip.key === 'search' ? '[data-unit-search]' : '.unit-filters > summary'); };
      container.append(button);
    }
    const reset = document.createElement('button');
    reset.type = 'button'; reset.className = 'unit-filter-reset'; reset.dataset.filterReset = ''; reset.textContent = 'Filter zurücksetzen';
    reset.onclick = () => { resetFilters({ keepYear: false }); renderFocused('[data-unit-search]'); };
    container.append(reset);
  }
  function renderLoadErrors() {
    const box = section.querySelector('[data-errors]');
    if (!box) return;
    box.replaceChildren();
    for (const message of loadErrors) {
      const line = document.createElement('p');
      line.textContent = message;
      box.append(line);
    }
  }
  // Aufklappmenues der Leiste: Esc schliesst das offene Menue und gibt den Fokus
  // an den Ausloeser zurueck; ein neues Menue schliesst die uebrigen.
  function bindToolbarMenus() {
    for (const menu of section.querySelectorAll('.unit-toolbar > details')) {
      const summary = menu.querySelector(':scope > summary');
      menu.addEventListener('keydown', event => {
        if (event.key !== 'Escape' || !menu.open) return;
        event.preventDefault(); event.stopPropagation();
        menu.open = false;
        summary?.focus();
      });
      summary?.addEventListener('click', () => {
        for (const other of section.querySelectorAll('.unit-toolbar > details[open]')) if (other !== menu) other.open = false;
      });
    }
  }
  function render() {
    actionSlots.clear();
    captureView();
    const optionsOpen = section.querySelector('[data-options-menu]')?.open || false;
    const years = [...new Set(units.flatMap(unit => (unit.data.einsatz || []).map(use => year(use.datum))))].sort().reverse();
    if (schoolYear && !years.includes(schoolYear)) schoolYear = '';
    const allUnits = displayedUnits();
    const classes = classChoices(allUnits);
    const selectedClass = classes.find(choice => choice.schoolClass === schoolClass && choice.half === schoolTerm)
      || classes.find(choice => choice.schoolClass === schoolClass) || classes[0];
    schoolClass = selectedClass?.schoolClass || ''; schoolTerm = selectedClass?.half || '';
    section.innerHTML = `<h2 class="visually-hidden">Unterrichtseinheiten</h2>
      <div class="unit-class-badges" role="group" aria-label="Klasse">${classes.map(choice => `<button type="button" data-class="${esc(choice.schoolClass)}" data-term="${choice.half}" aria-label="${choice.label === 'E' ? 'Einführungsphase' : choice.half ? choice.label : `Klasse ${choice.label}`}" aria-pressed="${choice.key === selectedClass?.key}">${esc(choice.label)}</button>`).join('')}</div>
      <div class="unit-toolbar">
        <input type="search" class="unit-search" data-unit-search value="${esc(searchFilter)}" placeholder="Einheiten durchsuchen" aria-label="Einheiten durchsuchen">
        ${filterMenuHtml({ years, schoolYear, tagFilter, completionFilter, subjectFilter, groupFilter, onlyUndated, searchFilter,
          subjects: [...new Set([...allUnits.map(unit => unit.fach), subjectFilter].filter(Boolean))].sort(),
          groups: [...new Set([...allUnits.filter(unit => unit.klasse === schoolClass).flatMap(unit => unitGroups(unit, groupDefaults, schoolYear)), groupFilter].filter(Boolean))].sort(),
          tags: [...new Set(allUnits.filter(unit => unit.klasse === schoolClass).flatMap(unit => unit.data.tags || []))].sort() })}
        <details class="unit-menu" data-add-menu><summary>Hinzufügen</summary>
          <div class="unit-menu-panel">
            <button type="button" class="unit-edit" data-new-unit>${typeIcon('plus')} Neue Lerneinheit</button>
            <button type="button" class="unit-edit" data-new-marker>Trenner hinzufügen</button>
            <button type="button" class="unit-edit" data-attach-folder>${typeIcon('folder')} Vorhandenen Ordner einbinden</button>
          </div>
        </details>
        <details class="unit-menu" data-options-menu><summary title="Weitere Optionen">Mehr</summary>
          <div class="unit-menu-panel">
            <button type="button" class="unit-edit" data-refresh>${typeIcon('refresh')} Aktualisieren</button>
          </div>
        </details>
        <button type="button" class="unit-exam-trigger" data-open-exam-archive aria-haspopup="dialog">Alte Klausuren</button>
        <label class="unit-toggle"><input type="checkbox" data-show-undated ${showUndated ? 'checked' : ''}> Undatierte Einheiten bearbeiten</label>
      </div>
      <div class="unit-filter-chips" data-filter-chips></div>
      <div data-errors role="alert"></div>
      <div data-new-unit-form></div><div data-attach-form></div><div data-theme-delete-form></div><p data-status role="status"></p><div data-groups></div>`;
    watchDetails(section.querySelector('.unit-filters'), 'filters');
    renderLoadErrors();
    const visibleUnits = allUnits.filter(unit => unit.klasse === schoolClass && passesFilters(unit, { completionFilter, tagFilter, subjectFilter, groupFilter, onlyUndated, groupDefaults, schoolYear, searchFilter }) && (uses(unit).length || unit.data.datumsneutral || ((showUndated || onlyUndated) && !(unit.data.einsatz || []).length) || drafts.has(unit.path) || quickDates.has(unit.path) || (justCreated.has(unit.path) && !(unit.data.einsatz || []).length)));
    const multipleSubjects = new Set(visibleUnits.map(unit => unit.fach).filter(Boolean)).size > 1;
    const container = section.querySelector('[data-groups]');
    // Karten sofort zeigen: die Terminzeilen haengen sich ein, sobald der
    // Kalender geantwortet hat. Bis dahin ist nur der Bereich „beschäftigt“.
    container.setAttribute('aria-busy', 'true');
    renderFilterChips(section.querySelector('[data-filter-chips]'), visibleUnits.length);
    // Eine Themeneinheit mit einzelnen Arbeiten darin ist selbst keine Klausur.
    const isExamFolder = unit => {
      const sheets = (unit.materialEntries || []).filter(entry => !entry.sourcePath && !entry.missing
        && entry.path.endsWith('.qmd') && !entry.solution && !entry.draft && !/[-_]entwurf\.qmd$/i.test(entry.path));
      return sheets.length > 0 && sheets.every(entry => entry.exam);
    };
    function unitCard(unit, sortDate) {
      const card = document.createElement('details');
      const isExam = unit.data.typ === 'klausur' || isExamFolder(unit);
      card.className = `unit-card${isExam ? ' unit-exam' : ''}`;
      card.dataset.sortDate = sortDate;
      card.dataset.unitPath = unit.path;
      // Share a native accordion group across units, including programmatic opens.
      card.setAttribute('name', 'material-ui-unit');
      watchDetails(card, `unit:${unit.path}`, justCreated.has(unit.path) || drafts.has(unit.path) || quickDates.has(unit.path));
      const fach = multipleSubjects && unit.fach ? `<small class="unit-fach">${esc(unit.fach)}</small>` : '';
      card.innerHTML = `<summary><span class="unit-drag-handle" aria-hidden="true" title="Auf eine freie Stunde ziehen"></span><span class="unit-when">${dateSummary(unit)}</span><span class="unit-head"><span class="unit-title">${esc(unit.data.titel)}</span>${isExam ? '<small class="unit-type">Klausur</small>' : ''}${fach}${undatedLabel(unit)}<small class="unit-completion ${unit.data.fertig ? 'is-done' : ''}">${unit.data.fertig ? 'Fertig' : 'In Bearbeitung'}</small></span><span class="unit-badges">${topicBadges(unit)}</span></summary>`;
      card.querySelector(':scope > summary').addEventListener('click', () => selectUnit(unit.path));
      const onOpen = () => {
        if (!card.open) return;
        card.removeEventListener('toggle', onOpen);
        mountCardDetails(card);
      };
      card.addEventListener('toggle', onOpen);
      cardDetails.set(card, () => {
        const description = unit.data.kurzbeschreibung.trim();
        const showDescription = description && !/^Materialien:/i.test(description) && description !== unit.data.titel;
        const tags = unit.data.tags || [];
        card.insertAdjacentHTML('beforeend', `
              <p class="unit-tags"${tags.length ? ' aria-label="Tags"' : ''} data-tags-row>${tags.map(tag => `<span class="tag-chip">${esc(tag)}</span>`).join(' ')}<button type="button" class="icon-button unit-inline-edit" data-edit-tags aria-label="${tags.length ? 'Tags bearbeiten' : 'Tags hinzufügen'}" title="${tags.length ? 'Tags bearbeiten' : 'Tags hinzufügen'}">${typeIcon('rename')}</button></p>
              <div data-quick-date-form></div><ul class="unit-materials" data-materials aria-label="Materialien"></ul>
              ${showDescription ? `<details class="unit-notes"><summary>Notizen<button type="button" class="icon-button unit-inline-edit" data-edit-notes aria-label="Notizen bearbeiten" title="Notizen bearbeiten">${typeIcon('rename')}</button></summary><p data-notes-text>${esc(description)}</p></details>` : ''}
              <div class="unit-actions"><button type="button" class="unit-edit" data-quick-date aria-label="Termine anzeigen und bearbeiten" title="Vorhandene Termine anzeigen und bearbeiten">${typeIcon('history')} Termine</button><button type="button" class="unit-edit" data-new-worksheet title="Neues Arbeitsblatt anlegen">${typeIcon('plus')} AB</button><button type="button" class="unit-edit" data-new-note title="Neue Notiz zur Einheit anlegen">${typeIcon('plus')} Notiz</button><button type="button" class="unit-edit" data-edit aria-label="Einheit bearbeiten">${typeIcon('settings')}<span>Bearbeiten</span></button></div><div data-editor></div>`);
        renderMaterials(unit, card.querySelector('[data-materials]'));
        if (isExam) {
          const archive = document.createElement('section');
          archive.className = 'unit-exam-archive';
          (card.querySelector('.unit-online-practice') || card.querySelector('[data-materials]')).after(archive);
          renderExamArchive(archive, getExamArchive(), { ...unit, thema: unit.data.thema }, examNavigation);
        }
        renderLernstand(unit, card);
        if (!unit.data.lernstand) renderUnitActions(unit, card.querySelector('.unit-actions'));
        card.querySelector('[data-new-note]').addEventListener('click', () => createNote(unit));
        card.querySelector('[data-new-worksheet]').addEventListener('click', () => createWorksheet(unit));
        card.querySelector('[data-quick-date]').onclick = () => {
          if (!quickDates.has(unit.path)) {
            const existing = existingDateRows(unit);
            quickDates.set(unit.path, { unit: structuredClone(unit), existing, dates: existing.length ? [] : [''], lerngruppe: '' });
          }
          selectUnit(unit.path); persistWorkspace(); renderQuickDates(unit, card); card.querySelector('.unit-quick-dates input[type=date]')?.focus();
        };
        if (quickDates.has(unit.path)) renderQuickDates(unit, card);
        for (const details of card.querySelectorAll('.unit-notes')) watchDetails(details, `${unit.path}:${details.className}`);
        card.querySelector('[data-edit]').addEventListener('click', () => edit(unit, card));
        if (drafts.has(unit.path)) edit(unit, card);
      });
      return card;
    }
    // Das Datum ordnet die Liste, das Thema steht als Badge an der Einheit: ein
    // Thema mit zwei Abschnitten braucht keine eigene Ueberschrift mehr.
    const cards = visibleUnits.map(unit => ({ unit, first: firstDate(unit) }));
    cards.sort((a, b) => a.first.localeCompare(b.first) || a.unit.data.titel.localeCompare(b.unit.data.titel, 'de'));
    const withoutDate = ({ unit, first }) => first === '9999' || unit.data.datumsneutral;
    for (const card of cards) if (!withoutDate(card)) container.append(unitCard(card.unit, card.first));
    // Datumsneutrale Einheiten und solche ohne Termin folgen am Ende: sie gehoeren
    // in keine Datumsfolge.
    const recurring = cards.filter(withoutDate);
    if (recurring.length) {
      const block = document.createElement('div');
      block.className = 'unit-recurring';
      block.dataset.sortDate = '9999';
      for (const card of recurring) block.append(unitCard(card.unit, card.first));
      container.append(block);
    }
    for (const card of container.querySelectorAll('.unit-card')) {
      if (card.open || drafts.has(card.dataset.unitPath) || quickDates.has(card.dataset.unitPath)) mountCardDetails(card);
    }
    if (!visibleUnits.length) {
      const empty = document.createElement('p');
      empty.className = 'unit-empty';
      empty.textContent = classes.length
        ? 'Keine Einheiten für diese Auswahl. Über „Hinzufügen“ kannst du eine Lerneinheit anlegen oder einen Ordner einbinden.'
        : 'Noch keine Unterrichtseinheiten angelegt. Über „Material suchen“ oben lässt sich vorhandenes Material durchsuchen, über „Hinzufügen“ eine erste Lerneinheit anlegen.';
      if (filtersActive(filterState())) {
        const reset = document.createElement('button');
        reset.type = 'button'; reset.className = 'unit-filter-reset'; reset.dataset.filterReset = ''; reset.textContent = 'Filter zurücksetzen';
        reset.onclick = () => { resetFilters({ keepYear: false }); renderFocused('[data-unit-search]'); };
        empty.append(' ', reset);
      }
      container.append(empty);
    }
    // Faecher der gewaehlten Klasse fuer die Auswahl im Trenner-Dialog; sichtbar sind
    // nur die Faecher, die in der aktuellen Auswahl wirklich vorkommen.
    const classSubjects = [...new Set(allUnits.filter(unit => unit.klasse === schoolClass)
      .map(unit => unit.fach).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'de'));
    const planningOptions = { host: container, api, schoolClass, schoolYear, schoolTerm,
      subjects: classSubjects, visibleSubjects: new Set(visibleUnits.map(unit => unit.fach).filter(Boolean)),
      assign: (event, row, trigger) => assignToLesson(event, row, trigger),
      move: (event, row, trigger, unitPath) => moveLesson(event, row, trigger, unitPath),
      create: event => {
        if (newUnitDraft) {
          section.querySelector('[data-status]').textContent = 'Bitte zuerst die angefangene Lerneinheit speichern oder abbrechen.';
          return;
        }
        newUnitDraft = { fach: event.teaching.fach || 'mathematik', klasse: schoolClass.replace('klasse-', ''),
          titel: '', thema: '', datum: event.startDate, lerngruppe: event.teaching.lerngruppe, datumsneutral: false };
        persistWorkspace(); renderNewUnitForm(); section.querySelector(".unit-create-form [name=thema]")?.focus();
      }
    };
    // RevealNavigationTarget muss spaeteren Fokus anstaendig liefern koennen:
    // Terminzeilen und freie Stunden entstehen nachtraeglich, focus() auf noch
    // nicht dargestellte Elemente bleibt wirkungslos.
    refreshPlanning = () => {
      const planning = renderUnitPlanning(planningOptions);
      pendingPlanning = planning;
      planning.finally(() => {
        if (pendingPlanning === planning) container.removeAttribute('aria-busy');
      });
    };
    refreshPlanning();
    section.querySelector('[data-new-marker]').onclick = () => editPlanningMarker(planningOptions);
    bindFilterMenu(section, { onYear: value => { schoolYear = value; renderFocused('[data-year]'); }, onCompletion: value => { completionFilter = value; renderFocused('[data-completion-filter]'); },
      onTags: value => { tagFilter = value; renderFocused('[data-tag-filter]'); },
      onSubject: value => { subjectFilter = value; renderFocused('[data-subject-filter]'); }, onGroup: value => { groupFilter = value; renderFocused('[data-group-filter]'); },
      // „Nur ohne Termin“ braucht die undatierten Einheiten; sonst bleibt der Filter wirkungslos.
      onOnlyUndated: value => { onlyUndated = value; if (value) showUndated = true; renderFocused('[data-only-undated]'); } });
    // Die Suche reagiert auf jeden Tastendruck, rendert aber gebündelt und gibt
    // den Fokus samt Schreibmarke an das Feld zurück.
    const searchInput = section.querySelector('[data-unit-search]');
    searchInput.addEventListener('input', () => {
      searchFilter = searchInput.value;
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => renderFocused('[data-unit-search]'), 150);
    });
    searchInput.addEventListener('keydown', event => { if (event.key === 'Escape' && searchInput.value) { searchFilter = ''; renderFocused('[data-unit-search]'); } });
    section.querySelectorAll('[data-class]').forEach(button => { button.onclick = () => { schoolClass = button.dataset.class; schoolTerm = button.dataset.term; resetFilters(); render(); }; });
    section.querySelector('[data-show-undated]').onchange = event => { showUndated = event.target.checked; renderFocused('[data-show-undated]'); };
    section.querySelector('[data-refresh]').onclick = () => load();
    section.querySelector('[data-open-exam-archive]').onclick = () => openExamArchive(getExamArchive(), examNavigation);
    section.querySelector('[data-new-unit]').onclick = () => {
      if (!newUnitDraft) newUnitDraft = { fach: units.find(unit => unit.klasse === schoolClass)?.fach || 'mathematik', klasse: schoolClass.replace('klasse-', '') || '05', titel: '', thema: '', datum: '', datumsneutral: false };
      persistWorkspace(); renderNewUnitForm(); section.querySelector(".unit-create-form [name=thema]")?.focus();
    };
    section.querySelector('[data-attach-folder]').onclick = () => attachFolder();
    renderNewUnitForm();
    renderAttachForm();
    renderThemeDeleteForm();
    markSelection();
    bindMenu('[data-add-menu]');
    bindToolbarMenus();
    section.querySelector('[data-options-menu]').open = optionsOpen;
    section.querySelector('[data-options-menu] button').addEventListener('click', () => { section.querySelector('[data-options-menu]').open = false; });
    section.dataset.positionKey = `${schoolClass}:${schoolTerm}:${schoolYear}:${tagFilter}:${completionFilter}:${subjectFilter}:${groupFilter}:${onlyUndated}:${searchFilter}`;
    skipCapture = false;
    // Der Fokus faellt beim Neuaufbau der Sektion auf den Body; nach einem
    // Filterwechsel kehrt er zum bedienten Element zurueck.
    if (pendingFocus) {
      const target = section.querySelector(pendingFocus);
      pendingFocus = '';
      if (target) {
        target.focus({ preventScroll: true });
        if (target.type === 'search') {
          try { target.setSelectionRange(target.value.length, target.value.length); } catch { /* Feld ohne Auswahlbereich */ }
        }
      }
    }
    persistWorkspace();
    const position = scrollPositions.get(section.dataset.positionKey) || 0;
    if (active) section.scrollTop = position;
    // Die Terminzeilen kommen nachtraeglich; dabei kann die Liste ihre Hoehe
    // aendern und der Browser die Position zuruecksetzen.
    const restoreKey = section.dataset.positionKey;
    pendingPlanning.finally(() => {
      if (active && position && section.dataset.positionKey === restoreKey && section.scrollTop < position) section.scrollTop = position;
    });
  }
  function applyNavigationTarget() {
    const unit = units.find(item => item.path === navigationTarget);
    if (!unit) return;
    captureView(); skipCapture = true;
    selectedUnitPath = unit.path; pendingRevealPath = '';
    schoolClass = unit.klasse; schoolYear = ''; schoolTerm = unitTerm(unit); searchFilter = ''; tagFilter = ''; completionFilter = ''; subjectFilter = ''; groupFilter = ''; onlyUndated = false; showUndated = true;
    expanded.set(`unit:${unit.path}`, true);
  }
  function revealNavigationTarget() {
    if (!navigationTarget) return;
    selectUnit(navigationTarget, true);
    const summary = section.querySelector('.unit-selected > summary');
    navigationTarget = '';
    if (!summary) return;
    if (summary.getClientRects().length) {
      summary.focus({ preventScroll: true });
      return;
    }
    // Noch verdeckt: Erst wenn die Gruppenliste nach dem Laden der
    // Kalenderdaten erscheint, ist die Ueberschrift fokussierbar. Nur
    // nachziehen, wenn der Fokus nicht inzwischen woanders liegt.
    const focusWhenShown = () => {
      if (summary.isConnected && document.activeElement === document.body) summary.focus({ preventScroll: true });
    };
    const wait = (pendingPlanning || Promise.resolve()).then(() => new Promise(resolve => setTimeout(resolve, 0)));
    wait.then(focusWhenShown);
  }
  // Material eines Einsatzes direkt öffnen (z. B. aus Heute oder Agenda); detail ist der Dokumentpfad.
  document.addEventListener('material-ui:open-material', event => {
    if (typeof event.detail === 'string' && event.detail) selectDocument(event.detail);
  });
  document.addEventListener('material-ui:open-unit', async event => {
    navigationTarget = event.detail;
    if (active) {
      applyNavigationTarget(); render(); revealNavigationTarget();
    } else if (!(await views.switchTo('units'))) {
      navigationTarget = '';
    }
  });
  // Einheit einer Stunde zuweisen, angestoßen aus Heute (Plugin „kalender“): detail = { event, row, trigger, notify, reload }.
  // Die Auswahl öffnet unter der Stunde; die Einheitenliste wird bei Bedarf erst geladen.
  document.addEventListener('material-ui:assign-unit', async ({ detail }) => {
    if (!detail?.event?.teaching?.klasse) return;
    if (!section) await views.prepare('units');
    if (!section) return;
    if (!units.length) await load();
    openAssignPicker({ row: detail.row, trigger: detail.trigger, event: detail.event, units: displayedUnits(), api,
      reload: async () => { await load(); await detail.reload?.(); }, notify: detail.notify || notifyAssignment,
      isBlocked: unit => drafts.has(unit.path) || quickDates.has(unit.path) });
  });
  // Status mit optionalem Rückgängig-Knopf (die Statuszeile wird bei jedem Render neu aufgebaut).
  function notifyAssignment(message, undo) {
    const status = section.querySelector('[data-status]');
    if (!status) return;
    status.textContent = message;
    if (!undo) return;
    const button = document.createElement('button'); button.type = 'button'; button.dataset.assignUndo = '';
    button.textContent = 'Rückgängig';
    button.onclick = async () => {
      button.disabled = true;
      try { await undo(); } catch (error) { status.textContent = error.message; }
    };
    status.append(' ', button);
  }
  function assignToLesson(event, row, trigger) {
    if (!event.teaching?.klasse) return;
    openAssignPicker({ row, trigger, event, units: displayedUnits(), api, reload: load, notify: notifyAssignment,
      isBlocked: unit => drafts.has(unit.path) || quickDates.has(unit.path) });
  }
  // Einsatz auf eine andere freie Stunde verschieben (Tastaturweg zum Ziehen am Griff der Stundenzeile).
  function moveLesson(event, row, trigger, unitPath) {
    const unit = displayedUnits().find(item => item.path === unitPath);
    if (!unit) return;
    const targets = [...section.querySelectorAll('[data-free-slot]')].map(slot => slot._planningEvent).filter(Boolean);
    openMovePicker({ row, trigger, unit, from: event, targets, api, reload: load, notify: notifyAssignment,
      isBlocked: item => drafts.has(item.path) || quickDates.has(item.path) });
  }
  const { renderNewUnitForm } = createUnitNewForm({ api, getSection: () => section, getUnits: () => units,
    getExamArchive, examNavigation,
    getDraft: () => newUnitDraft, setDraft: value => { newUnitDraft = value; }, persistWorkspace, watchDetails,
    normalizeThemeValue, isDeletingTheme: () => isDeletingTheme(), openThemeDeleteDialog: seed => openThemeDeleteDialog(seed),
    onCreated: created => {
      justCreated.add(created.path); schoolClass = created.klasse; schoolYear = ''; schoolTerm = unitTerm(created); persistWorkspace();
      units = [...units.filter(unit => unit.path !== created.path), created];
      navigationTarget = created.path;
      const previousShowUndated = showUndated;
      applyNavigationTarget(); showUndated = previousShowUndated;
      render(); revealNavigationTarget();
      section.querySelector('[data-status]').textContent = 'Lerneinheit angelegt.';
    } });
  const { openThemeDeleteDialog, renderThemeDeleteForm, isDeletingTheme } = createUnitThemeDelete({ api, getSection: () => section,
    getUnits: () => units, getSchoolClass: () => schoolClass, normalizeThemeValue, load,
    onThemeRemoved: (removed, replacement) => {
      // Angefangene Formulare sollen das gelöschte Thema nicht versehentlich neu anlegen.
      for (const draft of [newUnitDraft, attachDraft]) {
        if (draft && normalizeThemeValue(draft.thema || '') === removed) draft.thema = replacement;
      }
      persistWorkspace();
    } });
  const { attachFolder, renderAttachForm } = createUnitAttachForm({ api, views, getSection: () => section,
    getSchoolClass: () => schoolClass, getDraft: () => attachDraft, setDraft: value => { attachDraft = value; },
    persistWorkspace, groupSelect, labelDate, normalizeThemeValue, isDeletingTheme, openThemeDeleteDialog,
    onAttached: async (saved, datum) => {
      schoolClass = saved.klasse; schoolYear = year(datum); schoolTerm = unitTerm(saved); justCreated.add(saved.path); persistWorkspace();
      await load();
    } });
  const { renderQuickDates } = createUnitDates({ api, quickDates, savingDates, persistWorkspace, load, groupSelect, labelDate, year,
    unitTerm, existingDateRows, getSection: () => section,
    setView: view => { ({ schoolClass, schoolTerm, schoolYear } = view); } });
  const { edit } = createUnitEditor({
    api, drafts, saving, persistDrafts, groupSelect, labelDate,
    getSection: () => section,
    updateUnits: value => { units = value; render(); },
    load,
    themeOptions: unit => units.filter(item => item.klasse === unit.klasse
      && (item.fach || '').toLocaleLowerCase('de') === (unit.fach || '').toLocaleLowerCase('de'))
      .map(item => item.data.thema),
    onDeleteTheme: seed => openThemeDeleteDialog(seed)
  });
  let overviewRevision = '', loaded = false, loadSequence = 0, pendingLoad;
  function hasActiveEditor() {
    const focused = document.activeElement;
    return active && (saving.size || section.querySelector('.unit-inline-form, dialog[open]')
      || (section.contains(focused) && focused.matches('input, textarea, select')));
  }
  function load(options) {
    const pending = loadOverview(options).finally(() => {
      if (pendingLoad === pending) pendingLoad = null;
    });
    pendingLoad = pending;
    return pending;
  }
  async function loadOverview({ freshCalendar = true } = {}) {
    if (!section) return;
    // Nur ein bewusster Reload holt frische Kalenderdaten; Ansichtswechsel und
    // Filterwechsel nutzen den Cache in unit-planning.js.
    const sequence = ++loadSequence;
    if (freshCalendar) clearUnitPlanningCache();
    const headers = !freshCalendar && overviewRevision ? { 'If-None-Match': `"${overviewRevision}"` } : {};
    const unitsRequest = api('/api/units', { headers });
    const groupsRequest = api('/api/plugins/kalender/unit-groups').catch(() => ({ rows: [] }));
    // Bereits bekanntes Schuljahr: Termine parallel zu den Einheiten anfordern.
    if (schoolYear) preloadUnitPlanning({ api, schoolYear });
    try {
      const [data, { rows }] = await Promise.all([unitsRequest, groupsRequest]);
      if (sequence !== loadSequence) return;
      if (data === null) {
        const markersChanged = await refreshPlanningMarkers(api);
        if (sequence !== loadSequence) return;
        if (JSON.stringify(rows) !== JSON.stringify(groupDefaults)) {
          if (hasActiveEditor()) return;
          groupDefaults = rows;
          clearUnitPlanningCache();
          render();
        } else if (markersChanged) refreshPlanning?.();
        return;
      }
      if (!freshCalendar && loaded) {
        // A background response must not replace an inline edit or an open dialog.
        if (hasActiveEditor()) return;
        clearUnitPlanningCache();
      }
      const key = `material-ui:unit-drafts:${data.project}`;
      if (key !== draftKey) {
        draftKey = key; drafts.clear(); examArchiveStates.clear();
        workspaceKey = `material-ui:unit-workspace:${data.project}`;
        try {
          const stored = JSON.parse(sessionStorage.getItem(workspaceKey) || '{}');
          schoolClass = stored.schoolClass || ''; schoolTerm = stored.schoolTerm || ''; schoolYear = stored.schoolYear || '';
          showUndated = stored.showUndated === true; tagFilter = stored.tagFilter || '';
          completionFilter = normalizeCompletion(stored.completionFilter);
          subjectFilter = typeof stored.subjectFilter === 'string' ? stored.subjectFilter : '';
          groupFilter = typeof stored.groupFilter === 'string' ? stored.groupFilter : ''; onlyUndated = stored.onlyUndated === true;
          searchFilter = typeof stored.searchFilter === 'string' ? stored.searchFilter : '';
          // „Nur ohne Termin“ ist ohne die undatierten Einheiten nicht bedienbar.
          if (onlyUndated) showUndated = true;
          newUnitDraft = stored.newUnitDraft || null; attachDraft = stored.attachDraft || null;
          selectedUnitPath = stored.selectedUnitPath || ''; lastDocumentPath = stored.lastDocumentPath || ''; pendingRevealPath = stored.pendingRevealPath || '';
          for (const [map, entries] of [[expanded, stored.expanded], [scrollPositions, stored.scrollPositions],
            [quickDates, stored.quickDates], [examArchiveStates, stored.examArchiveStates]]) {
            map.clear(); for (const entry of entries || []) map.set(...entry);
          }
          justCreated.clear();
        } catch { /* Ignore damaged workspace storage; existing document drafts remain independent. */ }

        try { for (const [path, draft] of JSON.parse(sessionStorage.getItem(key) || '[]')) drafts.set(path, draft); } catch { /* Ignore damaged storage. */ }
      }
      preloadUnitPlanning({ api, schoolYear });
      groupDefaults = rows;
      overviewRevision = data.overviewRevision || '';
      loaded = true;
      loadErrors = data.errors || [];
      units = data.units;
      applyNavigationTarget(); render();
      const path = getDocumentPath();
      if (!navigationTarget && path && path !== lastDocumentPath) documentOpened(path);
      if (pendingRevealPath && active) { const target = pendingRevealPath; pendingRevealPath = ''; selectUnit(target, true, path); }
    } catch (error) {
      if (sequence !== loadSequence) return;
      let status = section.querySelector('[data-status]');
      if (!status) { status = document.createElement('p'); status.dataset.status = ''; section.prepend(status); }
      status.textContent = error.message;
    }
  }
  document.addEventListener('material-document-opened', event => documentOpened(event.detail?.path || ''));
  document.addEventListener('material-units-refresh', () => { load(); });
  views.registerView({ id: 'units', title: 'Unterrichtseinheiten', icon: 'lightbulb', order: 35,
    mount: target => {
      section = target; section.classList.add('units-view');
      const status = document.createElement('p');
      status.className = 'muted';
      status.dataset.status = '';
      status.setAttribute('role', 'status');
      status.textContent = 'Unterrichtseinheiten werden geladen …';
      section.append(status);
      bindMaterialDelegation();
      bindInlineEditDelegation();
      // Menues der Leiste sind Popover: ein Klick daneben schliesst sie.
      document.addEventListener('click', event => {
        for (const menu of section.querySelectorAll('.unit-toolbar > details[open]')) if (!menu.contains(event.target)) menu.open = false;
      });
      bindUnitDrag({ section, getUnits: displayedUnits, api, reload: load, notify: notifyAssignment,
        isBlocked: unit => drafts.has(unit.path) || quickDates.has(unit.path) });
      section.addEventListener('scroll', () => {
        if (!active || !section.dataset.positionKey) return;
        scrollPositions.set(section.dataset.positionKey, section.scrollTop);
        clearTimeout(scrollTimer); scrollTimer = setTimeout(persistWorkspace, 150);
      });
      window.addEventListener('pagehide', () => { captureView(); persistWorkspace(); });
      window.addEventListener('focus', async () => {
        if (!active || !loaded || pendingLoad) return;
        const sequence = loadSequence;
        if (await refreshPlanningMarkers(api) && active && sequence === loadSequence) refreshPlanning?.();
      });
    },
    onRefresh: () => load(),
    onPrepare: () => {
      const pending = pendingLoad ?? load({ freshCalendar: false });
      if (!loaded || (navigationTarget && !units.some(unit => unit.path === navigationTarget))) return pending;
      if (navigationTarget) { applyNavigationTarget(); render(); }
      else if (pendingRevealPath && !section.querySelector(`.unit-card[data-unit-path="${CSS.escape(pendingRevealPath)}"]`)) render();
    },
    onActivate: () => {
      active = true; skipCapture = true;
      if (navigationTarget) revealNavigationTarget();
      else if (pendingRevealPath) { const target = pendingRevealPath; pendingRevealPath = ''; selectUnit(target, true, getDocumentPath()); }
      else section.scrollTop = scrollPositions.get(section.dataset.positionKey) || 0;
      skipCapture = false;
    },
    onDeactivate: () => { captureView(); persistWorkspace(); active = false; }
  });
  return { refresh: load, attachFolder, registerAction };
}
