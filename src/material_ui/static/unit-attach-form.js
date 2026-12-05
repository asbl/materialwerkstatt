import { escapeHtml as esc } from './ui-utils.js';

// Formular „Vorhandenen Ordner einbinden“. Den Entwurf hält units.js (getDraft/setDraft),
// damit er mit dem Arbeitsstand gespeichert wird.
export function createUnitAttachForm({ api, views, getSection, getSchoolClass, getDraft, setDraft, persistWorkspace, groupSelect,
  labelDate, normalizeThemeValue, isDeletingTheme, openThemeDeleteDialog, onAttached }) {
  let attaching = false;
  async function attachFolder(path = null, reload = false) {
    if (!(await views.switchTo('units'))) return;
    if (getDraft() && !reload && (!path || path === getDraft().path)) { renderAttachForm(); return; }
    getSection().querySelector('[data-status]').textContent = 'Ordner werden geladen…';
    try {
      const query = path ? `path=${encodeURIComponent(path)}` : `klasse=${encodeURIComponent(getSchoolClass())}`;
      const payload = await api(`/api/units/folders?${query}`);
      const today = new Date();
      const datum = getDraft()?.datum || `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`;
      setDraft({ folders: payload.folders, path: path || '', search: '', datum, lerngruppe: getDraft()?.lerngruppe || '', titel: '', thema: '' });
      if (path && payload.folders[0]) {
        getDraft().titel = payload.folders[0].data.titel;
        getDraft().thema = payload.folders[0].data.thema;
      }
      persistWorkspace(); renderAttachForm();
      getSection().querySelector(getDraft().path ? '.unit-attach-form [name=datum]' : '[data-folder-search]')?.focus();
      getSection().querySelector('[data-status]').textContent = payload.errors.join('\n');
    } catch (error) { getSection().querySelector('[data-status]').textContent = error.message; }
  }
  function renderAttachForm() {
    const container = getSection().querySelector('[data-attach-form]');
    container.replaceChildren();
    if (!getDraft()) return;
    const form = document.createElement('form');
    form.className = 'unit-attach-form unit-create-form';
    form.innerHTML = `<strong>Vorhandenen Ordner einbinden</strong>
      <label>Ordner suchen<input type="search" data-folder-search value="${esc(getDraft().search)}" placeholder="Titel, Thema oder Ordnername"></label>
      <label>Ordner<select data-folder-picker size="6" required></select></label>
      <div data-attach-fields>
        <p data-selected-folder class="unit-empty"></p><p data-existing-uses class="unit-empty"></p>
        <label>Thema<select name="thema" required></select></label>
        <div data-attach-theme-new hidden><label>Neues Thema<input name="thema-new" placeholder="z. B. Potenzen"></label></div>
        <button type="button" data-theme-delete>Thema löschen…</button>
        <label>Titel der Lerneinheit<input name="titel" required value="${esc(getDraft().titel)}"></label>
        <label>Datum<input name="datum" type="date" required value="${esc(getDraft().datum)}"></label>
        <label>Lerngruppe${groupSelect(getDraft().lerngruppe)}</label>
      </div>
      <button type="submit" ${attaching ? 'disabled' : ''}>Einbinden und Datum speichern</button>
      <button type="button" data-cancel-attach>Abbrechen</button><p role="status"></p>`;
    const picker = form.querySelector('[data-folder-picker]');
    const NEW_THEME = '__new__';
    const themaSelect = form.elements['thema'];
    const themaWrap = form.querySelector('[data-attach-theme-new]');
    function selected() { return getDraft().folders.find(folder => folder.path === getDraft().path); }
    function folderThemes(folder) {
      return [...new Set(getDraft().folders.filter(item => item.klasse === folder.klasse
        && (item.fach || '').toLocaleLowerCase('de') === (folder.fach || '').toLocaleLowerCase('de'))
        .map(item => item.data.thema))].sort((a, b) => a.localeCompare(b, 'de'));
    }
    function isNewTheme() { return themaSelect.selectedOptions[0]?.dataset.new === '1'; }
    function currentThemaValue() { return isNewTheme() ? form.elements['thema-new'].value.trim() : themaSelect.value; }
    function refreshAttachThemeOptions(currentValue) {
      const folder = selected();
      const list = folder ? folderThemes(folder) : [];
      const normalized = currentValue ? normalizeThemeValue(currentValue) : '';
      const matchedIndex = normalized ? list.findIndex(theme => normalizeThemeValue(theme) === normalized) : -1;
      themaSelect.replaceChildren(...list.map(theme => {
        const option = document.createElement('option');
        option.value = theme; option.textContent = theme;
        return option;
      }));
      const newOption = document.createElement('option');
      newOption.value = NEW_THEME; newOption.textContent = '+ Neues Thema…'; newOption.dataset.new = '1';
      themaSelect.append(newOption);
      themaSelect.selectedIndex = matchedIndex === -1 ? list.length : matchedIndex;
      themaWrap.hidden = !isNewTheme();
      form.elements['thema-new'].required = isNewTheme();
      if (isNewTheme()) form.elements['thema-new'].value = currentValue || '';
      getDraft().thema = currentThemaValue();
    }
    function updateSelection() {
      const folder = picker.value === getDraft().path && !picker.disabled ? selected() : null;
      form.querySelector('[data-attach-fields]').hidden = !folder;
      form.querySelector('[type=submit]').disabled = !folder || attaching;
      form.querySelector('[data-selected-folder]').textContent = folder?.path || '';
      form.querySelector('[data-existing-uses]').textContent = folder?.data.einsatz?.length
        ? `Bisherige Einsätze bleiben erhalten: ${folder.data.einsatz.map(use => labelDate(use.datum)).join(' · ')}` : '';
    }
    function filterFolders() {
      const needle = getDraft().search.trim().toLocaleLowerCase('de');
      const folders = getDraft().folders.filter(folder => `${folder.path} ${folder.data.titel} ${folder.data.thema}`.toLocaleLowerCase('de').includes(needle));
      picker.replaceChildren();
      for (const folder of folders) {
        const option = document.createElement('option');
        option.value = folder.path;
        const parts = folder.path.split('/');
        const index = parts.findIndex(part => /^klasse-\d+$/.test(part));
        option.textContent = `${folder.fach} · ${parts.slice(index + 1).join(' / ') || folder.data.titel}${folder.gespeichert ? ' · Zusammenfassung vorhanden' : ''}`;
        option.title = folder.path;
        picker.append(option);
      }
      if (!folders.some(folder => folder.path === getDraft().path)) { getDraft().path = ''; getDraft().titel = ''; getDraft().thema = ''; }
      picker.value = getDraft().path;
      picker.disabled = !folders.length;
      form.querySelector('[role=status]').textContent = folders.length ? '' : 'Keine passenden Ordner gefunden.';
      updateSelection(); persistWorkspace();
    }
    picker.onchange = () => {
      getDraft().path = picker.value;
      const folder = selected();
      if (folder) {
        getDraft().titel = folder.data.titel; getDraft().thema = folder.data.thema;
        form.elements.titel.value = getDraft().titel;
        refreshAttachThemeOptions(getDraft().thema);
      }
      updateSelection(); persistWorkspace();
    };
    form.querySelector('[data-folder-search]').oninput = event => { getDraft().search = event.target.value; filterFolders(); };
    for (const key of ['titel', 'datum', 'lerngruppe']) {
      form.elements[key].oninput = () => { getDraft()[key] = form.elements[key].value; persistWorkspace(); };
    }
    themaSelect.addEventListener('change', () => {
      themaWrap.hidden = !isNewTheme();
      form.elements['thema-new'].required = isNewTheme();
      if (isNewTheme()) form.elements['thema-new'].focus();
      getDraft().thema = currentThemaValue();
      persistWorkspace();
    });
    form.elements['thema-new'].addEventListener('input', () => { getDraft().thema = currentThemaValue(); persistWorkspace(); });
    form.querySelector('[data-theme-delete]').onclick = () => {
      if (isDeletingTheme()) return;
      const folder = selected();
      openThemeDeleteDialog({ fach: folder?.fach || '', klasse: folder?.klasse || getSchoolClass(), thema: currentThemaValue() });
    };
    form.querySelector('[data-cancel-attach]').onclick = () => { if (!attaching) { setDraft(null); persistWorkspace(); container.replaceChildren(); } };
    form.onsubmit = async event => {
      event.preventDefault();
      const folder = selected();
      if (!folder || attaching || picker.disabled || picker.value !== folder.path) return;
      const payload = { path: folder.path, revision: folder.revision };
      for (const key of ['titel', 'datum', 'lerngruppe']) payload[key] = form.elements[key].value.trim();
      payload.thema = currentThemaValue();
      attaching = true; form.querySelector('[type=submit]').disabled = true;
      try {
        const saved = await api('/api/units/attach', { method: 'POST', body: JSON.stringify(payload) });
        setDraft(null);
        await onAttached(saved, payload.datum);
      } catch (error) {
        const status = form.querySelector('[role=status]');
        status.textContent = error.message;
        if (error.status === 409) {
          const reload = document.createElement('button');
          reload.type = 'button'; reload.textContent = 'Ordnerdaten neu laden';
          reload.onclick = () => attachFolder(folder.path, true);
          status.append(reload);
        }
      }
      finally { attaching = false; form.querySelector('[type=submit]').disabled = false; }
    };
    filterFolders(); updateSelection();
    if (selected()) refreshAttachThemeOptions(getDraft().thema);
    container.append(form);
  }
  return { attachFolder, renderAttachForm };
}
