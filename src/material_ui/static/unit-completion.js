import { matchesCompletion } from './unit-filters.js';

// Arbeitsblätter und Präsentationen tragen einen eigenen Fertig-Status.
export const hasDoneToggle = entry => entry.worksheet === true || entry.presentation === true;

// Fertig-Status der Einheiten: Knopf auf der Karte und Nachziehen der Anzeige nach dem Speichern.
export function createUnitCompletion({ api, getSection, getUnits, getCompletionFilter, saving, hasOpenChanges, render }) {
  function doneButton(unit) {
    const done = document.createElement('button');
    done.type = 'button';
    done.dataset.unitDone = '';
    done.textContent = unit.data.fertig ? '✓ Fertig' : 'Als fertig markieren';
    done.disabled = unit.data.fertig === true || saving.has(unit.path);
    done.addEventListener('click', async () => {
      if (saving.has(unit.path)) return;
      const status = getSection().querySelector('[data-status]');
      if (hasOpenChanges(unit.path)) {
        status.textContent = 'Bitte zuerst die offenen Änderungen der Einheit speichern.';
        return;
      }
      saving.add(unit.path); completionControls(unit.path, true);
      status.textContent = 'Fertig-Status wird gespeichert …';
      try {
        const saved = await api('/api/units', { method: 'POST', body: JSON.stringify({
          path: unit.path, revision: unit.revision, data: { ...unit.data, fertig: true },
        }) });
        saving.delete(unit.path);
        applyCompletion(saved);
      } catch (error) {
        status.textContent = error.message;
        completionControls(unit.path, false);
      } finally { saving.delete(unit.path); }
    });
    return done;
  }
  function applyCompletion(saved) {
    const unit = getUnits().find(item => item.path === saved.path);
    if (!unit) return;
    Object.assign(unit, saved);
    for (const entry of unit.materialEntries || []) {
      if (hasDoneToggle(entry)) entry.fertig = saved.data.arbeitsblaetter_fertig?.[entry.path] ?? saved.data.fertig === true;
    }
    for (const card of getSection().querySelectorAll('[data-unit-path]')) {
      if (card.dataset.unitPath !== unit.path) continue;
      const done = unit.data.fertig === true;
      const badge = card.querySelector('.unit-completion');
      if (badge) {
        badge.textContent = done ? 'Fertig' : 'In Bearbeitung';
        badge.classList.toggle('is-done', done);
      }
      for (const toggle of card.querySelectorAll('[data-worksheet-done]')) {
        toggle.checked = unit.materialEntries?.find(entry => entry.path === toggle.dataset.worksheetDone)?.fertig === true;
      }
      for (const button of card.querySelectorAll('[data-unit-done]')) button.textContent = done ? '✓ Fertig' : 'Als fertig markieren';
      if (!matchesCompletion({ data: { fertig: done } }, getCompletionFilter())) {
        card.remove();
        pruneEmptyGroups();
      }
    }
    completionControls(unit.path, false);
    getSection().querySelector('[data-status]').textContent = '';
  }
  // Ein Statusfilter darf keine leeren Themenkoepfe zuruecklassen: die letzte
  // Karte eines Themas nimmt den Rahmen mit. Bleibt gar nichts uebrig, zeigt
  // ein voller Aufbau den leeren Zustand samt Filter-Reset.
  function pruneEmptyGroups() {
    for (const group of getSection().querySelectorAll('.unit-topic, .unit-recurring')) {
      if (!group.querySelector('.unit-card')) group.remove();
    }
    if (!getSection().querySelector('[data-groups] .unit-card')) render();
  }
  function completionControls(path, disabled) {
    for (const card of getSection().querySelectorAll('[data-unit-path]')) {
      if (card.dataset.unitPath !== path) continue;
      for (const control of card.querySelectorAll('[data-worksheet-done], [data-unit-done]')) control.disabled = disabled || (control.hasAttribute('data-unit-done') && getUnits().find(unit => unit.path === path)?.data.fertig === true);
    }
  }
  return { doneButton, applyCompletion, completionControls };
}
