export function offlineButton(unit, api, isBlocked) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'unit-edit';
  button.textContent = 'Offline-Paket';
  button.onclick = () => {
    const dialog = document.createElement('dialog');
    dialog.className = 'unit-lernstand-dialog unit-offline';
    dialog.setAttribute('aria-label', 'Offline-Paket');
    dialog.innerHTML = `<h2>Offline-Paket</h2>
      <p>ZIP entpacken und index.html öffnen. Nur aktuelle PDFs werden übernommen.</p>
      <form><label>Ausgabe<select name="audience"><option value="student">Schülerfassung</option>
      <option value="teacher">Lehrkraft · auch private Fassungen und Lösungen</option></select></label>
      <label>Termin<select name="day"><option value="">Material der Einheit</option></select></label>
      <p data-hint></p><fieldset><legend>PDFs auswählen</legend></fieldset>
      <p role="status"></p><button type="submit">ZIP herunterladen</button>
      <button type="button" data-close>Schließen</button></form>`;
    const form = dialog.querySelector('form');
    const {day, audience} = form.elements;
    const uses = unit.data.einsatz || [];
    for (const date of [...new Set(uses.map(use => use.datum).filter(Boolean))].sort()) day.add(new Option(date, date));
    const list = form.querySelector('fieldset');
    const status = form.querySelector('[role=status]');
    function render() {
      const teacher = audience.value === 'teacher';
      dialog.querySelector('[data-hint]').textContent = teacher
        ? 'Privat für die Lehrkraft. Dieses Paket kann Lösungen enthalten.'
        : 'Nur fertige, frei lizenzierte Materialien mit online: true. Inhalte vor Weitergabe prüfen.';
      list.replaceChildren(list.querySelector('legend'));
      for (const entry of unit.materialEntries) {
        if (!entry.path.endsWith('.qmd') || entry.missing || entry.exam || entry.draft) continue;
        if (!(entry.solution ? teacher : entry.worksheet || entry.presentation)) continue;
        const dates = uses.filter(use => use.material === entry.path);
        if (day.value && !entry.solution && !(dates.length ? dates : uses.filter(u => !u.material)).some(u => u.datum === day.value)) continue;
        const label = document.createElement('label');
        const input = document.createElement('input');
        input.type = 'checkbox';
        input.name = 'materials';
        input.value = entry.path;
        input.disabled = !teacher && !entry.fertig;
        label.append(input, (entry.solution ? 'Lösung · ' : '') + entry.title + (input.disabled ? ' · noch nicht fertig' : ''));
        list.append(label);
      }
      status.textContent = list.querySelector('input') ? '' : 'Keine passenden Materialien.';
    }
    audience.onchange = day.onchange = render;
    render();
    form.onsubmit = async event => {
      event.preventDefault();
      if (isBlocked()) { status.textContent = 'Bitte zuerst die Einheit speichern.'; return; }
      const teacher = audience.value === 'teacher';
      const materials = new FormData(form).getAll('materials');
      if (!materials.length) { status.textContent = 'Bitte mindestens ein Material auswählen.'; return; }
      const submit = form.querySelector('[type=submit]');
      submit.disabled = audience.disabled = day.disabled = list.disabled = true;
      status.textContent = 'PDFs werden geprüft …';
      try {
        const blob = await api('/api/units/offline', {method: 'POST', responseType: 'blob', timeout: 600000,
          body: JSON.stringify({path: unit.path, revision: unit.revision, teacher, materials})});
        if (!dialog.open) return;
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = teacher ? 'unterricht-lehrkraft.zip' : 'unterricht.zip';
        a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 60000);
        dialog.close();
      } catch (error) { status.textContent = error.message; }
      finally { submit.disabled = audience.disabled = day.disabled = list.disabled = false; }
    };
    dialog.querySelector('[data-close]').onclick = () => dialog.close();
    dialog.onclose = () => dialog.remove();
    document.body.append(dialog);
    dialog.showModal();
  };
  return button;
}
