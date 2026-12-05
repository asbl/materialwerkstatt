// Online-Material: Rail-Ansicht "Online" — Vorschau der publish-fähigen Stunden,
// Build des Manifests und Publish (Dry-Run default) auf material.it-teaching.de.
export function register(ctx) {
  ctx.views.register({
    id: 'online-material',
    title: 'Online',
    icon: 'publish',
    order: 46,
    mount(section) {
      section.innerHTML = `
        <header class="om-header">
          <h2>Online-Material</h2>
          <label>Klasse <input data-om="klasse" type="text" placeholder="05" size="4"></label>
          <button type="button" data-om="preview">Vorschau laden</button>
          <button type="button" data-om="build">Manifest bauen</button>
          <button type="button" data-om="publish">Veröffentlichen (Dry-Run)</button>
        </header>
        <p class="om-status" data-om="status" role="status"></p>
        <div data-om="result"></div>`;
      const status = section.querySelector('[data-om="status"]');
      const result = section.querySelector('[data-om="result"]');
      const klasse = () => section.querySelector('[data-om="klasse"]').value.trim();
      const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

      async function call(path, body) {
        status.textContent = '…';
        try {
          const data = await ctx.api(`/api/plugins/online-material/${path}${path === 'preview' ? `?klasse=${encodeURIComponent(klasse())}` : ''}`,
            body ? { method: 'POST', body: JSON.stringify(body) } : undefined);
          status.textContent = '';
          return data;
        } catch (error) {
          status.textContent = error.message;
          throw error;
        }
      }

      function renderPreview(data) {
        if (!data.stunden.length) {
          result.innerHTML = '<p>Keine publish-fähigen Stunden (vergangen + Häkchen).</p>';
          return;
        }
        const rows = data.stunden.map(s => {
          const mats = (s.material || []).map(m => `${esc(m.titel)} (${m.pdf ? 'PDF' : 'PDF fehlt'})`).join(', ') || '—';
          const sets = (s.uebungen || []).map(u => `${esc(u.titel)}${u.pflicht ? ' · Pflicht' : ''}`).join(', ') || '—';
          return `<tr><td>${esc(s.datum)}</td><td>${esc(s.lerngruppe)}</td><td>${esc(s.titel)}</td>
            <td>${esc(s.due)}</td><td>${mats}</td><td>${sets}</td></tr>`;
        }).join('');
        const warn = [];
        if (data.not_online.length) warn.push('Nicht online-fähig (keine bereinigte Version): ' + data.not_online.join(', '));
        if (data.missing_pdf.length) warn.push('Online, aber PDF fehlt/veraltet: ' + data.missing_pdf.join(', '));
        result.innerHTML = `${warn.length ? `<p class="om-warn">${warn.map(esc).join('<br>')}</p>` : ''}
          <table class="om-table"><thead><tr><th>Datum</th><th>Gruppe</th><th>Stunde</th><th>Due</th><th>Material (bereinigt)</th><th>Übungen</th></tr></thead>
          <tbody>${rows}</tbody></table>`;
      }

      section.querySelector('[data-om="preview"]').onclick = async () => {
        try { renderPreview(await call('preview')); } catch { /* Status steht schon */ }
      };
      section.querySelector('[data-om="build"]').onclick = async () => {
        try {
          const data = await call('build', { klasse: klasse() });
          status.textContent = `Manifest gebaut: ${data.stunden} Stunden, ${data.pdfs.length} PDFs → ${data.target}`;
          renderPreview({ stunden: data.manifest.stunden, not_online: [], missing_pdf: [] });
        } catch { /* Status steht schon */ }
      };
      section.querySelector('[data-om="publish"]').onclick = async () => {
        try {
          const data = await call('publish', { klasse: klasse(), dry_run: true });
          status.textContent = data.dry_run ? `Dry-Run: ${data.command}` : `Veröffentlicht nach ${data.published}`;
        } catch { /* Status steht schon */ }
      };
    },
  });
}
