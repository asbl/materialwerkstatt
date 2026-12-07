import { escapeHtml as esc, normalizeSearch } from './ui-utils.js';

const classLabel = grade => grade ? `Klasse ${Number(grade.replace('klasse-', ''))}` : '';
const contextLabel = (...parts) => parts.filter(Boolean).join(' · ');

export function openUnitReusePicker({ api, units, draft, onApply }) {
  const selectedUnits = new Set(draft.quell_einheiten || []);
  const selectedMaterials = new Set(draft.quell_materialien || []);
  const dialog = document.createElement('dialog');
  dialog.className = 'unit-lernstand-dialog unit-reuse-dialog';
  dialog.setAttribute('aria-labelledby', 'unit-reuse-title');
  dialog.innerHTML = `
    <h2 id="unit-reuse-title">Vorhandenes übernehmen</h2>
    <div class="unit-reuse-filters">
      <label>Suche<input type="search" placeholder="z. B. Dividieren" autofocus></label>
      <label>Fach<select data-subject><option value="">Alle Fächer</option></select></label>
      <label>Klasse<select data-grade><option value="">Alle Klassen</option></select></label>
    </div>
    <fieldset class="unit-reuse-mode">
      <legend>Dateien übernehmen</legend>
      <label><input type="radio" name="unit-reuse-mode" value="kopieren"> Als Kopie – frei anpassbar, das Original bleibt</label>
      <label><input type="radio" name="unit-reuse-mode" value="verlinken"> Verlinken – Änderungen gelten auch im Original</label>
      <small>Original-PDFs werden immer verlinkt.</small>
    </fieldset>
    <div class="unit-reuse-results">
      <section><h3>Lerneinheiten</h3><div data-reuse-units></div></section>
      <section><h3>Einzelne Materialien</h3><div data-reuse-materials></div>
        <h4>Original-PDFs aus der Wissensbasis</h4>
        <p data-pdf-status role="status"></p><div data-reuse-pdfs></div>
      </section>
    </div>
    <footer>
      <span data-selection-count role="status"></span>
      <button type="button" data-clear>Auswahl leeren</button>
      <button type="button" data-apply>Auswahl übernehmen</button>
      <button type="button" data-cancel>Abbrechen</button>
    </footer>`;
  const search = dialog.querySelector('input[type=search]');
  const grade = dialog.querySelector('[data-grade]');
  const subject = dialog.querySelector('[data-subject]');
  const modes = [...dialog.querySelectorAll('[name=unit-reuse-mode]')];
  for (const input of modes) input.checked = input.value === (draft.quell_modus || 'kopieren');
  for (const name of [...new Set(units.map(unit => unit.fach).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'de'))) {
    subject.add(new Option(name[0].toLocaleUpperCase('de') + name.slice(1), name));
  }
  const targetSubject = normalizeSearch(draft.fach || '').trim();
  subject.value = [...subject.options].find(item => item.value && normalizeSearch(item.value) === targetSubject)?.value || '';
  for (let year = 1; year <= 13; year++) {
    grade.add(new Option(String(year), `klasse-${String(year).padStart(2, '0')}`));
  }
  const targetGrade = Number(draft.klasse.trim().replace(/^klasse-/, ''));
  grade.value = targetGrade >= 1 && targetGrade <= 13 ? `klasse-${String(targetGrade).padStart(2, '0')}` : '';
  const unitList = dialog.querySelector('[data-reuse-units]');
  const materialList = dialog.querySelector('[data-reuse-materials]');
  const pdfList = dialog.querySelector('[data-reuse-pdfs]');
  const pdfStatus = dialog.querySelector('[data-pdf-status]');
  const count = dialog.querySelector('[data-selection-count]');
  const clear = dialog.querySelector('[data-clear]');
  const materials = new Map();
  for (const unit of units) {
    for (const entry of unit.materialEntries || []) {
      if (entry.missing || entry.sourcePath?.startsWith('wissen/')) continue;
      const path = entry.sourcePath || `${unit.path}/${entry.path}`;
      const [subject, sourceGrade] = path.split('/').slice(1, 3);
      const owner = materials.get(path);
      if (!owner || (path.startsWith(`${unit.path}/`) && unit.path.length > owner.unitPath.length)) {
        materials.set(path, { ...entry, path, grade: sourceGrade, subject, unitPath: unit.path,
          context: contextLabel(entry.kind, subject, classLabel(sourceGrade), unit.data.thema) });
      }
    }
  }
  let searchTimer, pdfRequest;
  const unitFiles = new Map(units.map(unit => [unit.path, (unit.materialEntries || [])
    .filter(entry => !entry.missing).map(entry => entry.sourcePath || `${unit.path}/${entry.path}`)]));
  const files = count => `${count} ${count === 1 ? 'Datei' : 'Dateien'}`;

  function option(item, selected, preview = '') {
    return `<div class="unit-reuse-option">
      <label title="${esc(item.path)}"><input type="checkbox" value="${esc(item.path)}" ${selected.has(item.path) ? 'checked' : ''}>
        <span><strong>${esc(item.title)}</strong><small>${esc(item.context)}</small></span></label>
      ${preview}${item.snippet ? `<small>${esc(item.snippet)}</small>` : ''}
    </div>`;
  }
  function updateCount() {
    const total = new Set([...selectedMaterials, ...[...selectedUnits].flatMap(path => unitFiles.get(path) || [])]);
    count.textContent = `${selectedUnits.size} Einheiten · ${selectedMaterials.size} einzelne Materialien ausgewählt · zusammen ${files(total.size)}`;
    clear.disabled = !selectedUnits.size && !selectedMaterials.size;
  }
  function bindSelection(list, selected) {
    list.addEventListener('change', ({ target }) => {
      if (target.checked) selected.add(target.value);
      else selected.delete(target.value);
      updateCount();
    });
  }
  function renderLocal() {
    const terms = normalizeSearch(search.value).trim().split(/\s+/).filter(Boolean);
    const matches = text => terms.every(term => normalizeSearch(text).includes(term));
    unitList.innerHTML = units.filter(unit => (!grade.value || unit.klasse === grade.value) &&
      (!subject.value || unit.fach === subject.value) && matches([
      unit.data.titel, unit.data.thema, unit.data.kurzbeschreibung, unit.fach, ...(unit.data.tags || []),
      ...(unit.materialEntries || []).map(entry => entry.title),
    ].join(' '))).map(unit => option({
      path: unit.path, title: unit.data.titel,
      context: contextLabel(unit.fach, classLabel(unit.klasse), unit.data.thema, files(unitFiles.get(unit.path).length)),
    }, selectedUnits)).join('') || '<p>Keine passenden Lerneinheiten.</p>';
    materialList.innerHTML = [...materials.values()].filter(item => (!grade.value || item.grade === grade.value) &&
      (!subject.value || item.subject === subject.value) &&
      matches(contextLabel(item.title, item.context, item.path)))
      .map(item => option(item, selectedMaterials)).join('') || '<p>Keine passenden Unterrichtsmaterialien.</p>';
  }
  async function loadPdfs() {
    const request = new AbortController();
    pdfRequest = request;
    const params = new URLSearchParams({ q: search.value.trim(), grade: grade.value, subject: subject.value, area: 'wissen', kind: 'Original-PDF' });
    try {
      const data = await api(`/api/search?${params}`, { signal: request.signal });
      if (request.signal.aborted) return;
      const results = data.results.filter(entry => entry.source === 'original-pdf');
      pdfList.innerHTML = results.map(entry => option({
        ...entry, context: contextLabel(entry.subject, classLabel(entry.grade), entry.page && `Seite ${entry.page}`),
      }, selectedMaterials, `<a href="/api/pdf?path=${encodeURIComponent(entry.path)}#page=${entry.page || 1}" target="_blank" rel="noopener">PDF ansehen</a>`)).join('');
      pdfStatus.textContent = data.sourceErrors?.find(error => error.source === 'original-pdf')?.message ||
        (results.length >= 50 ? 'Nur die ersten 50 Treffer. Bitte die Suche eingrenzen.'
          : results.length ? '' : 'Keine passenden Original-PDFs.');
    } catch (error) {
      if (!request.signal.aborted) pdfStatus.textContent = error.message;
    }
  }
  function refresh(delay = 0) {
    renderLocal();
    pdfRequest?.abort();
    clearTimeout(searchTimer);
    pdfList.replaceChildren();
    pdfStatus.textContent = 'Original-PDFs werden gesucht …';
    searchTimer = setTimeout(loadPdfs, delay);
  }
  bindSelection(unitList, selectedUnits);
  bindSelection(materialList, selectedMaterials);
  bindSelection(pdfList, selectedMaterials);
  clear.onclick = () => {
    selectedUnits.clear();
    selectedMaterials.clear();
    for (const input of dialog.querySelectorAll('input[type=checkbox]')) input.checked = false;
    updateCount();
    search.focus();
  };
  dialog.querySelector('[data-apply]').onclick = () => {
    onApply({ quell_einheiten: [...selectedUnits], quell_materialien: [...selectedMaterials],
      quell_modus: modes.find(input => input.checked).value });
    dialog.close();
  };
  dialog.querySelector('[data-cancel]').onclick = () => dialog.close();
  dialog.addEventListener('keydown', event => event.stopPropagation());
  dialog.addEventListener('close', () => {
    clearTimeout(searchTimer);
    pdfRequest?.abort();
    dialog.remove();
  }, { once: true });
  search.addEventListener('input', () => refresh(250));
  grade.addEventListener('change', () => refresh());
  subject.addEventListener('change', () => refresh());
  document.body.append(dialog);
  dialog.showModal();
  updateCount();
  refresh();
}
