import { escapeHtml as esc } from './ui-utils.js';

export function useStatusLabel(use) {
  if (use.status === 'verwendet') return 'Verwendet';
  if (use.status === 'geplant') return 'Geplant';
  return 'Einsatz';
}

export function useStatusOptions(value = '', emptyLabel = 'Ohne Angabe') {
  return `<option value="">${emptyLabel}</option>
    <option value="geplant"${value === 'geplant' ? ' selected' : ''}>Geplant</option>
    <option value="verwendet"${value === 'verwendet' ? ' selected' : ''}>Verwendet</option>`;
}

const shortDate = new Intl.DateTimeFormat('de-DE', { day: 'numeric', month: 'short' });

// Plandatum der Einheit: der erste Termin ohne Materialbezug. Hat eine Einheit nur
// materialbezogene Termine, gilt der erste davon als Termin der Einheit. Dieses
// Datum erbt jedes Material, solange kein abweichender Einsatz eingetragen ist.
export function unitPlannedDate(unit) {
  const uses = (unit?.data?.einsatz || []).filter(use => use && use.datum);
  const unitUses = uses.filter(use => !use.material);
  return (unitUses.length ? unitUses : uses).map(use => use.datum).sort()[0] || '';
}

// Ohne eigenen Einsatz genügt das Plandatum: dann wird nichts gespeichert. Ein
// abweichendes Datum (oder ein Status bei bestehendem Einsatz) wird als eigener
// Einsatz gespeichert. Nur „Plandatum übernehmen" löst das Erben aus und zieht
// Notiz und Status an den Termin der Einheit um.
export function materialUseChange(uses, entryPath, preset, datum, inherit = false) {
  if (inherit) {
    if (!uses.length) return null;
    return {
      remove: uses.map(use => ({
        datum: use.datum, lerngruppe: use.lerngruppe || '', material: entryPath,
      })),
      mergeIntoUnit: true,
      inheritDate: preset,
    };
  }
  if (preset && datum === preset && !uses.length) return null;
  return { dates: [datum] };
}

export function materialUseButton({ unit, entry, groups, api, load, isBlocked, setBusy, labelDate, typeIcon, plannedDate }) {
  const preset = plannedDate ?? unitPlannedDate(unit);
  const uses = (unit.data.einsatz || []).filter(use => use.material === entry.path)
    .sort((a, b) => b.datum.localeCompare(a.datum));
  const latest = uses[0];
  const unused = !uses.length && (unit.data.nicht_verwendet || []).includes(entry.path);
  const used = uses.some(use => use.status === 'verwendet');
  const inherited = !uses.length && !unused && !!preset;
  const short = value => shortDate.format(new Date(`${value}T12:00:00`));
  const label = uses.length ? `${useStatusLabel(latest)} am ${short(latest.datum)}`
    : unused ? 'Nicht verwendet'
    : inherited ? `Einsatz ${short(preset)} · Plandatum`
    : 'Einsatz eintragen';
  const hint = unused ? ''
    : inherited ? `Geerbt vom Plandatum der Einheit (${labelDate(preset)}). Nur ändern, wenn dieses Material an einem anderen Tag eingesetzt wurde.`
    : preset ? `Plandatum der Einheit: ${labelDate(preset)}. Das Datum nur ändern, wenn dieses Material an einem anderen Tag eingesetzt wurde.` : '';
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'unit-edit unit-material-use';
  button.innerHTML = `${typeIcon('history')}<span>${esc(label)}</span>`;
  button.setAttribute('aria-haspopup', 'dialog');
  button.setAttribute('aria-label', `${label} · ${entry.title}`);
  if (inherited) button.title = hint;
  button.onclick = () => {
    const today = new Date().toLocaleDateString('sv-SE');
    const feedback = uses.find(use => use.status === 'verwendet' && use.datum <= today && use.notiz);
    const inheritedNotes = inherited ? unit.data.einsatz.filter(use => !use.material && use.datum === preset && use.notiz) : [];
    const dialog = document.createElement('dialog');
    dialog.className = 'unit-lernstand-dialog unit-marker-dialog';
    dialog.setAttribute('aria-labelledby', 'unit-material-use-title');
    dialog.innerHTML = `<h2 id="unit-material-use-title">${esc(entry.title)}</h2>
      ${uses.length ? `<ul aria-label="Bisherige Einsätze">${uses.map((use, index) => `<li><button type="button" data-use-index="${index}">${esc([
        useStatusLabel(use), labelDate(use.datum), use.lerngruppe, use.notiz, use.ueberarbeiten && 'Überarbeiten',
      ].filter(Boolean).join(' · '))}</button></li>`).join('')}</ul>` : ''}
      ${unused ? '<p>Als nicht verwendet vermerkt.</p>' : ''}
      ${feedback ? `<p>Letzte Rückmeldung · ${esc(labelDate(feedback.datum))} ${esc(feedback.lerngruppe || '')}<br>${esc(feedback.notiz)}</p>` : ''}
      ${inheritedNotes.map(use => `<p>Einheitsnotiz · ${esc(use.lerngruppe || '')} · ${esc(use.notiz)}</p>`).join('')}
      <form>
        ${hint ? `<p class="unit-material-use-hint">${esc(hint)}</p>` : ''}
        <label>Datum<input name="datum" type="date" required autofocus value="${esc(latest?.datum || preset)}"></label>
        <label>Lerngruppe<input name="lerngruppe" value="${esc(latest?.lerngruppe || '')}" list="unit-material-use-groups" placeholder="Automatisch nach Schuljahr"></label>
        <datalist id="unit-material-use-groups">${groups.map(group => `<option value="${esc(group)}"></option>`).join('')}</datalist>
        <label>Status<select name="status">${useStatusOptions(latest?.status, 'Ohne Angabe')}</select></label>
        <label>Rückmeldung für diesen Einsatz<textarea name="notiz" rows="3" placeholder="Was möchtest du beim nächsten Mal ändern?">${esc(latest?.notiz || '')}</textarea></label>
        <label class="unit-review-flag"><input type="checkbox" name="ueberarbeiten" ${latest?.ueberarbeiten ? 'checked' : ''}> Überarbeitung vormerken</label>
        <div class="unit-material-use-actions">
          <button type="submit">Einsatz speichern</button>
          ${used ? '' : `<button type="button" data-unused>${unused ? 'Vermerk entfernen' : 'Nicht verwendet'}</button>`}
          ${uses.length && preset ? '<button type="button" data-inherit>Plandatum übernehmen</button>' : ''}
          <button type="button" data-close>Schließen</button>
        </div>
        ${!used && !unused && uses.length ? '<p>Bei „Nicht verwendet“ bleiben die Termine bei der Einheit, ohne dieses Material.</p>' : ''}
        <p role="status"></p>
      </form>`;
    const form = dialog.querySelector('form');
    const submit = form.querySelector('[type=submit]');
    const status = form.querySelector('[role=status]');
    const revision = unit.revision;
    const fields = form.elements;
    const selected = () => uses.find(use => use.datum === fields.datum.value &&
      (use.lerngruppe || '') === fields.lerngruppe.value.trim());
    const refresh = () => {
      const current = selected();
      fields.status.value = current?.status || '';
      fields.notiz.value = current?.notiz || '';
      fields.ueberarbeiten.checked = Boolean(current?.ueberarbeiten);
    };
    for (const previous of dialog.querySelectorAll('[data-use-index]')) {
      previous.onclick = () => {
        const use = uses[Number(previous.dataset.useIndex)];
        fields.datum.value = use.datum;
        fields.lerngruppe.value = use.lerngruppe || '';
        refresh();
        fields.notiz.focus();
      };
    }
    form.addEventListener('change', event => {
      if ([fields.datum, fields.lerngruppe].includes(event.target)) refresh();
    });
    dialog.querySelector('[data-close]').onclick = () => { if (!submit.disabled) dialog.close(); };
    dialog.addEventListener('cancel', event => { if (submit.disabled) event.preventDefault(); });
    dialog.addEventListener('close', () => dialog.remove(), { once: true });
    const save = async change => {
      if (isBlocked()) {
        status.textContent = 'Bitte zuerst die offenen Änderungen der Einheit speichern.';
        return;
      }
      form.querySelectorAll('button').forEach(item => { item.disabled = true; });
      setBusy(true);
      status.textContent = '';
      try {
        await api('/api/units/dates', { method: 'POST', body: JSON.stringify({
          path: unit.path, revision, material: entry.path, ...change,
        }) });
        dialog.close();
        await load();
      } catch (error) {
        status.textContent = error.message;
        if (error.status === 409) {
          status.textContent = 'Die Einheit wurde zwischenzeitlich geändert. Bitte Rückmeldung kopieren und Einheit neu laden.';
        }
      } finally {
        setBusy(false);
        form.querySelectorAll('button').forEach(item => { item.disabled = false; });
      }
    };
    form.onsubmit = event => {
      event.preventDefault();
      const datum = form.elements.datum.value;
      if (!datum) return;
      const change = materialUseChange(uses, entry.path, preset, datum)
        || (fields.notiz.value.trim() || fields.status.value || fields.ueberarbeiten.checked ? { dates: [datum] } : null);
      if (!change) { dialog.close(); return; }
      if (change.dates) {
        change.lerngruppe = fields.lerngruppe.value;
        change.notiz = fields.notiz.value;
        change.ueberarbeiten = fields.ueberarbeiten.checked;
        if (!fields.status.value && selected()?.status) change.clearStatus = true;
        if (form.elements.status.value) change.status = form.elements.status.value;
      }
      save(change);
    };
    const inheritButton = form.querySelector('[data-inherit]');
    if (inheritButton) inheritButton.onclick = () => {
      const change = materialUseChange(uses, entry.path, preset, preset, true);
      if (change?.remove) save(change);
    };
    const toggleUnused = form.querySelector('[data-unused]');
    if (toggleUnused) toggleUnused.onclick = () => save({ unused: !unused });
    document.body.append(dialog);
    dialog.showModal();
  };
  return button;
}
