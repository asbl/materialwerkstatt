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
          <p class="om-purpose">Stellt vergangene Unterrichtsstunden mit ihren Arbeitsblättern auf
            material.it-teaching.de — dorthin, wo deine Klassen nachschauen.</p>
          <label class="om-filter">Klasse <input data-om="klasse" type="text" placeholder="alle" size="4"></label>
        </header>
        <p class="om-status" data-om="status" role="status"></p>
        <div data-om="result"></div>
        <ol class="om-steps">
          <li><button type="button" data-om="preview">Vorschau laden</button>
            <span>Stand anzeigen, ändert nichts.</span></li>
          <li><button type="button" data-om="build">Dateien vorbereiten</button>
            <span>schreibt build/online/&lt;Klasse&gt;/.</span></li>
          <li><button type="button" data-om="publish">Veröffentlichen</button>
            <span>überträgt sie auf den Server.</span></li>
        </ol>
        <details class="om-help">
          <summary>Was die Wörter bedeuten</summary>
          <p><strong>Abgehakt:</strong> in der Einheit steht „fertig“ bzw. das Arbeitsblatt ist
            abgehakt. Nur solche Stunden gehen online, und nur wenn ihr Datum vorbei ist.</p>
          <p><strong>Bereinigt:</strong> Material mit fremden Rechten wird nur in der freigegebenen
            Fassung hochgeladen (online_datei im QMD), sonst gar nicht.</p>
          <p><strong>Probelauf:</strong> der Befehl wird nur angezeigt, es wird nichts übertragen.
            Hochladen braucht ein Ziel in der .env: OM_PUBLISH_URL + OM_PUBLISH_KEY (HTTPS) oder
            OM_PUBLISH_TARGET (rsync). Ohne Ziel bleibt „Veröffentlichen“ ein Probelauf.</p>
          <p><strong>Klasse:</strong> leer heißt alle Klassen; „05“ entspricht klasse-05.</p>
        </details>`;
      const status = section.querySelector('[data-om="status"]');
      const result = section.querySelector('[data-om="result"]');
      const klasse = () => section.querySelector('[data-om="klasse"]').value.trim();
      const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

      // 2026-11-20 -> 20.11.2026; 2026-11-20T23:59:00 -> 20.11.2026, 23:59
      function datum(iso) {
        const match = /^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?/.exec(String(iso ?? ''));
        if (!match) return esc(iso);
        const [, jahr, monat, tag, stunde, minute] = match;
        return `${tag}.${monat}.${jahr}${stunde ? `, ${stunde}:${minute}` : ''}`;
      }

      async function call(path, body) {
        status.textContent = '…';
        try {
          const data = await ctx.api(`/api/plugins/online-material/${path}${path === 'preview' ? `?klasse=${encodeURIComponent(klasse())}` : ''}`,
            body ? { method: 'POST', body: JSON.stringify(body) } : undefined);
          status.textContent = '';
          return data;
        } catch (error) {
          status.textContent = describe(error, path);
          throw error;
        }
      }

      // Fehler in „was ist zu tun“ übersetzen statt den Servertext durchzureichen.
      function describe(error, path) {
        if (error.status === 404) {
          return 'Der Server kennt diese Adresse nicht — Oberfläche und Server passen nicht zusammen. Im Einstellungsmenü „Server neu starten“ wählen und die Seite neu laden.';
        }
        if (path === 'publish' && error.status === 400) return `${error.message} Zuerst „Dateien vorbereiten“.`;
        return error.message;
      }

      function stunde(stunde) {
        const material = (stunde.material || [])
          .map(m => `${esc(m.titel)} ${m.pdf ? '<span class="om-flag">PDF</span>' : '<span class="om-flag om-missing">PDF fehlt</span>'}`)
          .join(' · ') || '<span class="om-missing">kein bereinigtes Material</span>';
        const uebungen = (stunde.uebungen || [])
          .map(u => `${esc(u.titel)}${u.pflicht ? ' (Pflicht)' : ''}`).join(' · ');
        return `<li>
          <div class="om-row-head"><strong>${datum(stunde.datum)}</strong>${stunde.lerngruppe ? ` · ${esc(stunde.lerngruppe)}` : ''}</div>
          <div>${esc(stunde.titel)}</div>
          <div class="om-row-meta">${material}${uebungen ? ` · Übungen: ${uebungen}` : ''}
            · fällig ${datum(stunde.due)}</div>
        </li>`;
      }

      function renderWartet(wartet) {
        if (!wartet.length) return '';
        const rows = wartet.map(w => `<li>
          <div class="om-row-head"><strong>${datum(w.datum)}</strong>${w.lerngruppe ? ` · ${esc(w.lerngruppe)}` : ''}</div>
          <div>${esc(w.titel)}</div>
          <div class="om-row-meta om-missing">${esc(w.grund)}${w.material ? ` (${esc(w.material)})` : ''}
            — Häkchen setzen in ${esc(w.einheit)}</div>
        </li>`).join('');
        return `<h3 class="om-sub">Wartet auf ein Häkchen (${wartet.length})</h3>
          <p class="om-hint">Diese Stunden sind vorbei, gehen aber erst online, wenn du sie abhakst —
            an der Einheit selbst oder am Arbeitsblatt des Einsatzes.</p>
          <ul class="om-list">${rows}</ul>`;
      }

      function zielHinweis(ziel) {
        if (ziel?.bereit) return '';
        return `<p class="om-note">Hochladen ist noch nicht eingerichtet — „Veröffentlichen“ zeigt
          deshalb nur den Befehl (Probelauf).</p>`;
      }

      function renderPreview(data) {
        const warn = [];
        if (data.not_online.length) warn.push('Nicht zum Online-Stellen freigegeben (online: true fehlt im QMD): ' + data.not_online.join(', '));
        if (data.missing_pdf.length) warn.push('Freigegeben, aber PDF fehlt oder ist veraltet: ' + data.missing_pdf.join(', '));
        if (data.lizenz_gesperrt.length) warn.push('Lizenz nicht frei und keine bereinigte Datei — Veröffentlichen gesperrt: ' + data.lizenz_gesperrt.join(', '));
        if ((data.uebungen_fehler || []).length) warn.push('Übung wird nicht veröffentlicht: ' + data.uebungen_fehler.join(' · '));
        const warnHtml = warn.length ? `<p class="om-warn">${warn.map(esc).join('<br>')}</p>` : '';
        const klausur = (data.klausur_gesperrt || []).length
          ? `<p class="om-note">Klausuren bleiben immer privat: ${esc(data.klausur_gesperrt.join(', '))}</p>` : '';
        const wartet = data.wartet || [];
        const scoped = data.klasse === 'alle' ? '' : ` in Klasse ${String(data.klasse).replace(/^klasse-/, '')}`;
        const hint = zielHinweis(data.ziel);
        if (!data.stunden.length) {
          // Wartet etwas auf ein Häkchen, ist das die Antwort — nicht die allgemeine Erklärung.
          result.innerHTML = `${warnHtml}${wartet.length
            ? `<p class="om-summary">Nichts zu veröffentlichen${esc(scoped)} · Stand ${datum(data.today)}</p>${renderWartet(wartet)}${klausur}`
            : `<p class="om-empty">Nichts zu veröffentlichen${esc(scoped)} (Stand ${datum(data.today)}).
                Stunden erscheinen hier, sobald in einer Einheit unter „einsatz“ ein Datum in der
                Vergangenheit steht und das Material abgehakt ist.</p>`}${hint}`;
          return;
        }
        result.innerHTML = `${warnHtml}
          <p class="om-summary">${data.stunden.length === 1 ? '1 Stunde würde veröffentlicht' : `${data.stunden.length} Stunden würden veröffentlicht`}${esc(scoped)} · Stand ${datum(data.today)}</p>
          <ul class="om-list">${data.stunden.map(stunde).join('')}</ul>
          ${renderWartet(wartet)}${klausur}${hint}`;
      }

      section.querySelector('[data-om="preview"]').onclick = async () => {
        try { renderPreview(await call('preview')); } catch { /* Status steht schon */ }
      };
      section.querySelector('[data-om="build"]').onclick = async () => {
        try {
          const data = await call('build', { klasse: klasse() });
          status.textContent = `Vorbereitet: ${data.stunden} Stunden, ${data.pdfs.length} PDFs in ${data.target}`;
          renderPreview({ stunden: data.manifest.stunden, not_online: [], missing_pdf: [], lizenz_gesperrt: [],
            klasse: data.target.split('/').pop(), today: data.manifest.generated.slice(0, 10), wartet: [] });
        } catch { /* Status steht schon */ }
      };
      section.querySelector('[data-om="publish"]').onclick = async () => {
        try {
          const probe = await call('publish', { klasse: klasse(), dry_run: true });
          if (!probe.url) {
            status.textContent = `Probelauf, nichts übertragen: ${probe.command || probe.hinweis || ''}`;
            return;
          }
          status.textContent = '';
          const go = document.createElement('button');
          go.type = 'button';
          go.textContent = `Jetzt nach ${new URL(probe.url).host} übertragen`;
          go.onclick = async () => {
            go.disabled = true;
            try {
              const data = await call('publish', { klasse: klasse(), dry_run: false });
              status.textContent = `Veröffentlicht: ${data.response || data.url}${data.hinweis ? ' — ' + data.hinweis : ''}`;
              go.remove();
            } catch { go.disabled = false; }
          };
          status.replaceChildren(document.createTextNode('Bereit zum Übertragen. '), go);
        } catch { /* Status steht schon */ }
      };

      // Ohne Klick sichtbar: die Ansicht zeigt beim Öffnen den aktuellen Stand.
      section.querySelector('[data-om="preview"]').click();
    },
  });
}
