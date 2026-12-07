import { escapeHtml as esc, normalizeSearch, pairMaterialEntries } from './ui-utils.js';

const searchKey = value => normalizeSearch(value).replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
const gradeKey = value => String(value || '').replace(/^klasse-0?/, '').replace(/^0/, '');
const subjectLabel = value => value ? value[0].toLocaleUpperCase('de') + value.slice(1) : '';
const label = 'Alte Klausuren';
const collator = new Intl.Collator('de', { numeric: true });

function indexExam(unit, entry, solutions = []) {
  const title = entry?.title || unit.data.titel;
  const grade = gradeKey(unit.klasse);
  const titleKey = searchKey(title);
  const topicKey = searchKey(unit.data.thema || '');
  const tags = [...(entry?.tags || []), ...(unit.data.tags || [])];
  const text = searchKey([title, entry?.path, unit.data.thema, unit.data.kurzbeschreibung,
    ...tags, unit.fach, grade && `Klasse ${grade}`].filter(Boolean).join(' '));
  const uses = (unit.data.einsatz || []).filter(use => !entry || !use.material || use.material === entry.relativePath);
  const useDates = uses.filter(use => use.status !== 'geplant').map(use => use.datum).sort().reverse();
  return { unit, entry, solutions, title, titleKey, topicKey, text, grade, uses, useDates,
    subjectKey: searchKey(unit.fach || ''), topicText: searchKey([title, unit.data.thema, ...tags].filter(Boolean).join(' ')) };
}

export function collectExams(units) {
  const files = new Map();
  const pdfs = new Map();
  for (const unit of units) {
    for (const entry of [...(unit.materialEntries || []), ...(unit.examPdfs || [])]) {
      if (entry.missing) continue;
      const path = entry.sourcePath || `${unit.path}/${entry.path}`;
      const isPdf = entry.kind === 'Original-PDF';
      if (isPdf ? !entry.exam : entry.sourcePath || !path.endsWith('.qmd')) continue;
      const entries = isPdf ? pdfs : files;
      const current = entries.get(path);
      if (current && !current.sourcePath && entry.sourcePath) continue;
      if (!current || (current.sourcePath && !entry.sourcePath) || current.unit.path.length < unit.path.length) {
        entries.set(path, { ...entry, path, relativePath: entry.path, unit });
      }
    }
  }
  const exams = [];
  for (const { entry, solutions } of pairMaterialEntries([...files.values()])) {
    if (!entry.exam || entry.solution) continue;
    const canonical = entry.path.replace(/[-_]entwurf\.qmd$/i, '.qmd');
    if (canonical !== entry.path && files.get(canonical)?.exam) continue;
    exams.push(indexExam(entry.unit, entry, solutions));
  }
  for (const entry of pdfs.values()) exams.push(indexExam(entry.unit, entry));
  const folders = new Set();
  for (const { unit } of exams) {
    const parts = unit.path.split('/');
    while (parts.length > 3) {
      folders.add(parts.join('/'));
      parts.pop();
    }
  }
  for (const unit of units) {
    if (unit.data.typ === 'klausur' && !folders.has(unit.path)) {
      exams.push(indexExam(unit));
    }
  }
  return exams;
}

function examResults(exams, context) {
  const words = [...new Set(searchKey(context.thema || '').split(' ').filter(word => word.length >= 4))];
  const subject = searchKey(context.fach || '');
  const grade = gradeKey(context.klasse);
  const today = new Date().toLocaleDateString('sv-SE');
  const results = [];
  for (const exam of exams) {
    const { unit } = exam;
    if (context.path && (unit.path === context.path || unit.path.startsWith(`${context.path}/`))) continue;
    if (context.path && exam.entry?.path.startsWith(`${context.path}/`)) continue;
    const date = exam.useDates.find(value => value <= today) || '';
    if (!date && exam.uses.length) continue;
    const topicMatches = words.filter(word => exam.topicText.includes(word)).length;
    const sameSubject = Boolean(subject) && exam.subjectKey === subject;
    const rank = (sameSubject ? 2 : 0) + (grade && exam.grade === grade ? 1 : 0)
      + (topicMatches ? (sameSubject ? 8 : 4) : 0);
    results.push({ ...exam, rank, date, topicMatches });
  }
  return results.sort((a, b) => b.rank - a.rank || b.topicMatches - a.topicMatches || compareRecent(a, b));
}

function compareRecent(a, b) {
  return b.date.localeCompare(a.date) || collator.compare(a.title, b.title);
}

function searchScore(exam, query, terms) {
  if (exam.titleKey === query) return 4;
  if (terms.every(term => exam.titleKey.includes(term))) return 3;
  if (terms.every(term => exam.topicKey.includes(term))) return 2;
  if (terms.some(term => exam.titleKey.includes(term) || exam.topicKey.includes(term))) return 1;
  return 0;
}

function examList(results, typeIcon) {
  return `<ul class="unit-exam-list">${results.map(({ unit, entry, solutions, title, date, grade }) => {
    const pdf = entry?.kind === 'Original-PDF';
    const context = [unit.data.thema, subjectLabel(unit.fach), grade && `Klasse ${grade}`,
      date ? date.split('-').reverse().join('.') : 'Ohne Datum', pdf && 'PDF'].filter(Boolean).join(' · ');
    let main = `<button type="button" class="unit-exam-title" data-exam-unit="${esc(unit.path)}">${esc(title)}</button>`;
    if (pdf) {
      main = `<a class="unit-exam-title" href="/api/pdf?path=${encodeURIComponent(entry.path)}" target="_blank" rel="noopener">${esc(title)}</a>`;
    } else if (entry) {
      main = `<a class="unit-exam-title" href="?path=${encodeURIComponent(entry.path)}" data-exam-document="${esc(entry.path)}">${esc(title)}</a>`;
    }
    return `<li>
      <span class="unit-exam-icon">${typeIcon(pdf ? 'pdf' : entry ? 'file' : 'folder')}</span>
      <div class="unit-exam-details">${main}${context ? `<small>${esc(context)}</small>` : ''}</div>
      ${solutions.map((solution, index) => {
        const label = solutions.length === 1 ? 'Lösung' : `Lösung ${index + 1}`;
        return `<a class="unit-exam-solution" href="?path=${encodeURIComponent(solution.path)}" data-exam-document="${esc(solution.path)}" aria-label="${label} zu ${esc(title)}">${typeIcon('solution')}<span>${label}</span></a>`;
      }).join('')}
    </li>`;
  }).join('')}</ul>`;
}

function activateExam(event, { openDocument, openUnit }, close) {
  const target = event.target.closest('[data-exam-document], [data-exam-unit]');
  if (!target || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  close?.();
  if (target.dataset.examDocument) openDocument(target.dataset.examDocument);
  else openUnit(target.dataset.examUnit);
}

export function renderExamArchive(host, exams, context, navigation) {
  const results = examResults(exams, context);
  const { typeIcon } = navigation;
  host.innerHTML = `<h3>${label}</h3>
    ${results.length ? examList(results.slice(0, 3), typeIcon) : '<p class="unit-exam-empty">Keine anderen Klausuren im Fundus.</p>'}
    ${results.length ? `<button type="button" class="unit-exam-all" data-exam-all aria-haspopup="dialog"><span>Alle alten Klausuren (${results.length})</span>${typeIcon('chevron-right')}</button>` : ''}`;
  host.onclick = event => activateExam(event, navigation);
  const all = host.querySelector('[data-exam-all]');
  if (all) all.onclick = () => showExamArchive(results, context, navigation);
}

export function openExamArchive(exams, navigation) {
  showExamArchive(examResults(exams, {}), {}, navigation);
}

function showExamArchive(results, context, navigation) {
  const { typeIcon, getState, saveState } = navigation;
  const contextual = Boolean(context.path || context.thema || context.fach || context.klasse);
  const key = context.path || (contextual ? `new:${searchKey(context.fach || '')}:${gradeKey(context.klasse)}:${searchKey(context.thema || '')}` : 'all');
  const state = getState(key) || {};
  const subjects = [...new Set(results.map(exam => exam.unit.fach).filter(Boolean))]
    .sort(collator.compare);
  const grades = [...new Set(results.map(exam => gradeKey(exam.unit.klasse)).filter(Boolean))]
    .sort(collator.compare);
  const dialog = document.createElement('dialog');
  dialog.className = 'unit-exam-archive-dialog';
  dialog.setAttribute('aria-labelledby', 'unit-exam-archive-title');
  dialog.innerHTML = `<header class="unit-exam-dialog-header">
    <div class="unit-exam-dialog-heading">
      <h2 id="unit-exam-archive-title">${label}</h2>
      <button type="button" class="icon-button" data-close aria-label="Schließen" title="Schließen">${typeIcon('close')}</button>
    </div>
    <div class="unit-exam-filters">
      <label>Klausuren durchsuchen <input type="search" placeholder="Titel, Thema oder Stichwort" autofocus></label>
      <label>Fach <select data-exam-subject><option value="">Alle Fächer</option>
        ${subjects.map(subject => `<option value="${esc(subject)}">${esc(subjectLabel(subject))}</option>`).join('')}
      </select></label>
      <label>Klasse <select data-exam-grade><option value="">Alle Klassen</option>
        ${grades.map(grade => `<option value="${esc(grade)}">Klasse ${esc(grade)}</option>`).join('')}
      </select></label>
      <label>Sortierung <select data-exam-sort><option value="auto">Automatisch</option>
        <option value="recent">Zuletzt eingesetzt</option>
      </select></label>
    </div>
    <div class="unit-exam-result-bar">
      <p data-exam-count role="status"></p>
      <button type="button" data-exam-reset hidden>Suche und Filter zurücksetzen</button>
    </div>
  </header>
  <div class="unit-exam-results" data-exam-results></div>`;
  const search = dialog.querySelector('input');
  const subject = dialog.querySelector('[data-exam-subject]');
  const grade = dialog.querySelector('[data-exam-grade]');
  const sort = dialog.querySelector('[data-exam-sort]');
  const autoSort = sort.options[0];
  const count = dialog.querySelector('[data-exam-count]');
  const reset = dialog.querySelector('[data-exam-reset]');
  const list = dialog.querySelector('[data-exam-results]');
  search.value = state.query || '';
  subject.value = subjects.includes(state.subject) ? state.subject : '';
  grade.value = grades.includes(state.grade) ? state.grade : '';
  sort.value = state.sort === 'recent' ? state.sort : 'auto';
  function renderResults() {
    const query = searchKey(search.value);
    const terms = query ? query.split(' ') : [];
    const filtered = results.filter(exam => (!subject.value || exam.unit.fach === subject.value)
      && (!grade.value || exam.grade === grade.value)
      && terms.every(term => exam.text.includes(term)));
    let matches = filtered;
    if (sort.value === 'recent') {
      matches.sort(compareRecent);
    } else if (query) {
      matches = filtered.map(exam => ({ exam, score: searchScore(exam, query, terms) }))
        .sort((a, b) => b.score - a.score).map(match => match.exam);
    }
    autoSort.textContent = query ? 'Suchrelevanz' : contextual ? 'Passend zur Einheit' : 'Automatisch';
    const filteredByCriteria = Boolean(query || subject.value || grade.value);
    count.textContent = filteredByCriteria ? `${matches.length} von ${results.length} Klausuren` : `${results.length} Klausuren`;
    reset.hidden = !search.value && !subject.value && !grade.value && sort.value === 'auto';
    list.innerHTML = matches.length ? examList(matches, typeIcon) : '<p class="unit-exam-empty">Keine passenden Klausuren.</p>';
    list.scrollTop = 0;
  }
  search.oninput = renderResults;
  subject.onchange = grade.onchange = sort.onchange = renderResults;
  reset.onclick = () => {
    search.value = subject.value = grade.value = '';
    sort.value = 'auto';
    search.focus();
    renderResults();
  };
  renderResults();
  function close() {
    saveState(key, { query: search.value, subject: subject.value, grade: grade.value, sort: sort.value, scrollTop: list.scrollTop });
    dialog.close();
  }
  dialog.querySelector('[data-close]').onclick = close;
  dialog.onclick = event => activateExam(event, navigation, close);
  dialog.addEventListener('cancel', event => { event.preventDefault(); close(); });
  dialog.addEventListener('keydown', event => event.stopPropagation());
  dialog.addEventListener('close', () => dialog.remove(), { once: true });
  document.body.append(dialog);
  dialog.showModal();
  list.scrollTop = state.scrollTop || 0;
}
