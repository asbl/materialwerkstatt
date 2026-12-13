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

export function materialUseButton({ unit, entry, groups, api, load, isBlocked, setBusy, labelDate, typeIcon }) {
  const uses = (unit.data.einsatz || []).filter(use => use.material === entry.path)
    .sort((a, b) => b.datum.localeCompare(a.datum));
  const latest = uses[0];
  const unused = !latest && (unit.data.nicht_verwendet || []).includes(entry.path);
  const used = uses.some(use => use.status === 'verwendet');
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'unit-edit unit-material-use';
  const label = latest ? `${useStatusLabel(latest)} am ${shortDate.format(new Date(`${latest.datum}T12:00:00`))}` : unused ? 'Nicht verwendet' : 'Einsatz eintragen';
  button.innerHTML = `${typeIcon('history')}<span>${esc(label)}</span>`;
  button.setAttribute('aria-haspopup', 'dialog');
  button.setAttribute('aria-label', `${label} · ${entry.title}`);
  button.onclick = () => {
    const dialog = document.createElement('dialog');
    dialog.className = 'unit-lernstand-dialog unit-marker-dialog';
    dialog.setAttribute('aria-labelledby', 'unit-material-use-title');
    dialog.innerHTML = `<h2 id="unit-material-use-title">${esc(entry.title)}</h2>
      ${uses.length ? `<ul aria-label="Bisherige Einsätze">${uses.map(use => `<li>${esc([
        useStatusLabel(use), labelDate(use.datum), use.lerngruppe, use.notiz,
      ].filter(Boolean).join(' · '))}</li>`).join('')}</ul>` : ''}
      ${unused ? '<p>Als nicht verwendet vermerkt.</p>' : ''}
      <form>
        <label>Datum<input name="datum" type="date" required autofocus></label>
        <label>Lerngruppe<input name="lerngruppe" list="unit-material-use-groups" placeholder="Automatisch nach Schuljahr"></label>
        <datalist id="unit-material-use-groups">${groups.map(group => `<option value="${esc(group)}"></option>`).join('')}</datalist>
        <label>Status<select name="status" required>${useStatusOptions('', 'Bitte wählen')}</select></label>
        <div class="unit-material-use-actions">
          <button type="submit">Einsatz speichern</button>
          ${used ? '' : `<button type="button" data-unused>${unused ? 'Vermerk entfernen' : 'Nicht verwendet'}</button>`}
          <button type="button" data-close>Schließen</button>
        </div>
        ${!used && !unused && uses.length ? '<p>Bei „Nicht verwendet“ bleiben die Termine bei der Einheit, ohne dieses Material.</p>' : ''}
        <p role="status"></p>
      </form>`;
    const form = dialog.querySelector('form');
    const submit = form.querySelector('[type=submit]');
    const status = form.querySelector('[role=status]');
    let revision = unit.revision;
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
          try {
            const data = await api('/api/units');
            const current = data.units.find(item => item.path === unit.path);
            if (current?.materialEntries?.some(item => item.path === entry.path && !item.missing)) {
              revision = current.revision;
              status.textContent = 'Die Einheit wurde zwischenzeitlich geändert. Prüfe deine Eingaben und speichere erneut.';
            }
          } catch { /* Die ursprüngliche Meldung bleibt sichtbar. */ }
        }
      } finally {
        setBusy(false);
        form.querySelectorAll('button').forEach(item => { item.disabled = false; });
      }
    };
    form.onsubmit = event => {
      event.preventDefault();
      save({ dates: [form.elements.datum.value],
        lerngruppe: form.elements.lerngruppe.value, status: form.elements.status.value });
    };
    const toggleUnused = form.querySelector('[data-unused]');
    if (toggleUnused) toggleUnused.onclick = () => save({ unused: !unused });
    document.body.append(dialog);
    dialog.showModal();
  };
  return button;
}
