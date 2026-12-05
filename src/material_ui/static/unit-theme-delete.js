// Dialog „Thema löschen“: Entwurf und laufendes Löschen bleiben im Modul.
export function createUnitThemeDelete({ api, getSection, getUnits, getSchoolClass, normalizeThemeValue, onThemeRemoved, load }) {
  let themeDeleteDraft = null, deletingTheme = false;
  function openThemeDeleteDialog(seed = {}) {
    if (deletingTheme) return;
    const grade = /^(?:klasse-)?(\d{1,2})$/.exec((seed.klasse || getSchoolClass() || '').trim());
    const klassen = [...new Set(getUnits().map(unit => unit.klasse))].sort((a, b) => a.localeCompare(b, 'de', { numeric: true }));
    const klasse = grade ? `klasse-${grade[1].padStart(2, '0')}` : klassen[0] || '';
    themeDeleteDraft = { klasse, fach: (seed.fach || '').trim(), thema: seed.thema || '', ersatz: '', ersatzNew: '' };
    renderThemeDeleteForm();
    getSection().querySelector('[data-theme-delete-form] [name=thema]')?.focus();
  }
  function renderThemeDeleteForm() {
    const container = getSection().querySelector('[data-theme-delete-form]');
    if (!container) return;
    container.replaceChildren();
    if (!themeDeleteDraft) return;
    const form = document.createElement('form');
    form.className = 'unit-create-form unit-theme-delete-form';
    form.innerHTML = `<strong>Thema löschen</strong>
      <div class="grid"><label>Fach<select name="fach" required></select></label><label>Klasse<select name="klasse" required></select></label></div>
      <label>Zu löschendes Thema<select name="thema" required></select></label>
      <label>Einheiten übernehmen in<select name="ersatz" required></select></label>
      <div data-ersatz-new-wrap hidden><label>Neues Thema<input name="ersatz-new" placeholder="z. B. Potenzen"></label></div>
      <p class="muted" data-theme-count></p>
      <button type="submit" ${deletingTheme ? 'disabled' : ''}>Thema löschen</button><button type="button" data-cancel-theme-delete>Abbrechen</button><p role="status"></p>`;
    const NEW_THEME = '__new__';
    const themaSelect = form.elements['thema'];
    const ersatzSelect = form.elements['ersatz'];
    const ersatzWrap = form.querySelector('[data-ersatz-new-wrap]');
    function klassen() { return [...new Set(getUnits().map(unit => unit.klasse))].sort((a, b) => a.localeCompare(b, 'de', { numeric: true })); }
    function faecher() {
      return [...new Set(getUnits().filter(unit => unit.klasse === themeDeleteDraft.klasse).map(unit => unit.fach).filter(Boolean))]
        .sort((a, b) => a.localeCompare(b, 'de'));
    }
    function themes() {
      const fach = themeDeleteDraft.fach.toLocaleLowerCase('de');
      return [...new Set(getUnits().filter(unit => unit.klasse === themeDeleteDraft.klasse
        && (unit.fach || '').toLocaleLowerCase('de') === fach).map(unit => unit.data.thema))]
        .sort((a, b) => a.localeCompare(b, 'de'));
    }
    function affectedUnits(thema) {
      return getUnits().filter(unit => unit.klasse === themeDeleteDraft.klasse
        && (unit.fach || '').toLocaleLowerCase('de') === themeDeleteDraft.fach.toLocaleLowerCase('de')
        && normalizeThemeValue(unit.data.thema) === normalizeThemeValue(thema));
    }
    function optionNode(value) {
      const option = document.createElement('option');
      option.value = value; option.textContent = value;
      return option;
    }
    function newOptionNode() {
      const option = document.createElement('option');
      option.value = NEW_THEME; option.textContent = '+ Neues Thema…'; option.dataset.new = '1';
      return option;
    }
    function refreshBase() {
      const list = klassen();
      form.elements.klasse.replaceChildren(...list.map(optionNode));
      form.elements.klasse.value = list.includes(themeDeleteDraft.klasse) ? themeDeleteDraft.klasse : list[0] || '';
      themeDeleteDraft.klasse = form.elements.klasse.value;
      const subjects = faecher();
      form.elements.fach.replaceChildren(...subjects.map(optionNode));
      const matchedFach = subjects.find(subject => subject.toLocaleLowerCase('de') === themeDeleteDraft.fach.toLocaleLowerCase('de'));
      form.elements.fach.value = matchedFach || subjects[0] || '';
      themeDeleteDraft.fach = form.elements.fach.value;
      refreshThemes();
    }
    function refreshThemes() {
      const list = themes();
      themaSelect.replaceChildren(...list.map(optionNode));
      const matched = list.find(theme => normalizeThemeValue(theme) === normalizeThemeValue(themeDeleteDraft.thema));
      themaSelect.value = matched || list[0] || '';
      themeDeleteDraft.thema = themaSelect.value;
      refreshErsatz();
    }
    function refreshErsatz() {
      const current = normalizeThemeValue(themeDeleteDraft.thema);
      const remaining = themes().filter(theme => normalizeThemeValue(theme) !== current);
      ersatzSelect.replaceChildren(...remaining.map(optionNode), newOptionNode());
      const matched = themeDeleteDraft.ersatz
        && remaining.find(theme => normalizeThemeValue(theme) === normalizeThemeValue(themeDeleteDraft.ersatz));
      if (matched) {
        ersatzSelect.value = matched;
        ersatzWrap.hidden = true;
        form.elements['ersatz-new'].required = false;
      } else {
        ersatzSelect.value = NEW_THEME;
        ersatzWrap.hidden = false;
        form.elements['ersatz-new'].required = true;
        form.elements['ersatz-new'].value = themeDeleteDraft.ersatz || '';
      }
      updateCount();
    }
    function currentErsatzValue() {
      return ersatzSelect.selectedOptions[0]?.dataset.new === '1'
        ? form.elements['ersatz-new'].value.trim() : ersatzSelect.value;
    }
    function updateCount() {
      const affected = affectedUnits(themeDeleteDraft.thema);
      form.querySelector('[data-theme-count]').textContent = affected.length
        ? `${affected.length} ${affected.length === 1 ? 'Einheit gehört' : 'Einheiten gehören'} zu diesem Thema.`
        : 'Keine Einheiten mit diesem Thema.';
    }
    form.elements.klasse.addEventListener('change', () => {
      themeDeleteDraft.klasse = form.elements.klasse.value;
      themeDeleteDraft.fach = ''; themeDeleteDraft.thema = ''; themeDeleteDraft.ersatz = '';
      refreshBase();
    });
    form.elements.fach.addEventListener('change', () => {
      themeDeleteDraft.fach = form.elements.fach.value;
      themeDeleteDraft.thema = ''; themeDeleteDraft.ersatz = '';
      refreshThemes();
    });
    themaSelect.addEventListener('change', () => { themeDeleteDraft.thema = themaSelect.value; refreshErsatz(); });
    ersatzSelect.addEventListener('change', () => {
      const isNew = ersatzSelect.selectedOptions[0]?.dataset.new === '1';
      themeDeleteDraft.ersatz = currentErsatzValue();
      ersatzWrap.hidden = !isNew;
      form.elements['ersatz-new'].required = isNew;
      if (isNew) form.elements['ersatz-new'].focus();
    });
    form.elements['ersatz-new'].addEventListener('input', () => { themeDeleteDraft.ersatz = currentErsatzValue(); });
    form.querySelector('[data-cancel-theme-delete]').onclick = () => {
      if (deletingTheme) return;
      themeDeleteDraft = null; renderThemeDeleteForm();
    };
    form.onsubmit = async event => {
      event.preventDefault();
      if (deletingTheme || !themeDeleteDraft) return;
      const thema = themaSelect.value;
      const ersatz = currentErsatzValue();
      if (!ersatz) { form.querySelector('[role=status]').textContent = 'Bitte ein Ersatzthema angeben.'; return; }
      const affected = affectedUnits(thema);
      if (!window.confirm(`Thema „${thema}" löschen? ${affected.length} ${affected.length === 1 ? 'Einheit wechselt' : 'Einheiten wechseln'} zum Thema „${ersatz}".`)) return;
      deletingTheme = true; form.querySelector('[type=submit]').disabled = true;
      try {
        const result = await api('/api/units/theme-delete', { method: 'POST',
          body: JSON.stringify({ fach: themeDeleteDraft.fach, klasse: themeDeleteDraft.klasse, thema, ersatz }) });
        const removed = normalizeThemeValue(result.removed || thema);
        onThemeRemoved(removed, result.ersatz);
        themeDeleteDraft = null; renderThemeDeleteForm();
        await load();
        getSection().querySelector('[data-status]').textContent = `Thema gelöscht. ${result.updated.length} ${result.updated.length === 1 ? 'Einheit gehört' : 'Einheiten gehören'} jetzt zu „${result.ersatz}".`;
      } catch (error) {
        form.querySelector('[role=status]').textContent = error.message;
        if (form.isConnected) form.querySelector('[type=submit]').disabled = false;
      } finally { deletingTheme = false; }
    };
    if (!klassen().length) form.querySelector('[role=status]').textContent = 'Keine Klassen mit Einheiten gefunden.';
    refreshBase();
    container.append(form);
  }
  return { openThemeDeleteDialog, renderThemeDeleteForm, isDeletingTheme: () => deletingTheme };
}
