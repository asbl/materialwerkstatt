// Online-Material: Stundenübersicht und Veröffentlichungsvorschau je Klasse.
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
          <p class="om-purpose">Überträgt Arbeitsblätter und Übungen als Klassenpaket an Classroom.
            Welche Version Lernende sehen, bestimmt die zugeordnete Ansicht.</p>
          <label class="om-filter">Klasse <input data-om="klasse" type="text" placeholder="alle" size="4"></label>
        </header>
        <p class="om-status" data-om="status" role="status"></p>
        <div class="om-actions">
          <button type="button" data-om="preview">Stunden anzeigen</button>
          <button type="button" data-om="prepare">Veröffentlichung prüfen</button>
        </div>
        <div data-om="review"></div>
        <div data-om="result"></div>
        <details class="om-help">
          <summary>Was die Wörter bedeuten</summary>
          <p><strong>Abgehakt:</strong> Nur abgehakte Einsätze gehen online, nach ihrem Datum oder
            mit ausdrücklicher Vorabfreigabe. Ein Arbeitsblatt mit eigenem Termin erscheint nur dort.</p>
          <p><strong>Material:</strong> „Stunden anzeigen“ prüft nur. „Veröffentlichung prüfen“ baut fehlende
            oder veraltete Dateien der freigegebenen Quellen neu. Bereinigte Fremdmaterialien bleiben unverändert.</p>
          <p><strong>Bereinigt:</strong> Material mit fremden Rechten wird nur in der freigegebenen
            Fassung hochgeladen (online_datei im QMD), sonst gar nicht.</p>
          <p><strong>Veröffentlichung:</strong> „Veröffentlichung prüfen“ bereitet die Dateien vor und
            vergleicht sie mit dem Online-Stand. Hochladen braucht ein Ziel in der .env:
            Für Classroom die Materialdomain (OM_PUBLISH_URL) und den Materialschlüssel (OM_PUBLISH_KEY) eintragen. OM_PUBLISH_TARGET ist nur für separate rsync-Ziele vorgesehen.</p>
          <p><strong>Lösungen:</strong> gefunden wie in der Arbeitsblatt-Ansicht (zugeordnet, <code>loesung:</code>
            im Arbeitsblatt oder gleichnamige …-loesung). „Lösungen bis hier freigeben“ gibt sie für die
            gewählte Stunde und alle älteren frei, je Klasse. Notizen und Klausuren gehen nie online.</p>
          <p><strong>Klasse:</strong> leer zeigt alle Klassen. Veröffentlicht wird jeweils eine Klasse,
            zum Beispiel „05“.</p>
        </details>`;
      const status = section.querySelector('[data-om="status"]');
      const result = section.querySelector('[data-om="result"]');
      const review = section.querySelector('[data-om="review"]');
      const classInput = section.querySelector('[data-om="klasse"]');
      const previewButton = section.querySelector('[data-om="preview"]');
      const prepareButton = section.querySelector('[data-om="prepare"]');
      const klasse = () => classInput.value.trim();
      const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
      let busy = false;

      function setBusy(value) {
        busy = value;
        classInput.disabled = value;
        previewButton.disabled = value;
        prepareButton.disabled = value || !klasse();
        result.querySelectorAll('[data-om-bis]').forEach(button => { button.disabled = value; });
      }

      classInput.addEventListener('input', () => {
        review.replaceChildren();
        result.replaceChildren();
        status.textContent = '';
        setBusy(false);
      });

      // 2026-11-20 -> 20.11.2026; 2026-11-20T23:59:00 -> 20.11.2026, 23:59
      function datum(iso) {
        const match = /^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?/.exec(String(iso ?? ''));
        if (!match) return esc(iso);
        const [, jahr, monat, tag, stunde, minute] = match;
        return `${tag}.${monat}.${jahr}${stunde ? `, ${stunde}:${minute}` : ''}`;
      }

      async function run(action) {
        if (busy) return;
        setBusy(true);
        status.textContent = '…';
        try {
          await action();
        } catch (error) {
          status.textContent = error.status === 404
            ? 'Der Server kennt diese Adresse nicht. Server neu starten und die Seite neu laden.'
            : error.message;
        } finally {
          setBusy(false);
        }
      }

      function call(path, body) {
        const options = body ? { method: 'POST', body: JSON.stringify(body) } : {};
        return ctx.api(`/api/plugins/online-material/${path}${path === 'preview' ? `?klasse=${encodeURIComponent(klasse())}` : ''}`,
          { ...options, timeout: ['prepare', 'publish'].includes(path) ? 650_000 : 120_000 });
      }

      // Lösungsfreigabe je Klasse: ein Datum. Lösungen aller Stunden bis einschließlich dieses Datums
      // gehen mit; neuere bleiben privat, bis die Markierung weiterrückt.
      function loesungenInfo(stunde) {
        const online = stunde.loesungen_online || 0;
        const privat = stunde.loesungen_privat || 0;
        const teile = [];
        if (online) teile.push(`<span class="om-loesung-online">${online === 1 ? '1 Lösung zur Veröffentlichung' : `${online} Lösungen zur Veröffentlichung`}</span>`);
        if (privat) teile.push(`${privat === 1 ? '1 Lösung privat' : `${privat} Lösungen privat`}`);
        if ((stunde.loesungen_ohne_pdf || []).length) teile.push(`<span class="om-missing">Lösung ohne PDF: ${esc(stunde.loesungen_ohne_pdf.join(', '))}</span>`);
        return teile.join(' · ');
      }

      function stunde(stunde, bis, editable) {
        const material = (stunde.material || [])
          .map(m => {
            const formats = [m.pdf && 'PDF', m.url && ({ folien: 'Folien', excalideck: 'Excalideck' }[m.html_art] || 'HTML'),
              m.quelle && 'QMD-Download'].filter(Boolean);
            return esc(m.titel) + ' ' + formats.map(f => `<span class="om-flag">${f}</span>`).join(' ');
          })
          .join(' · ') || '<span class="om-missing">kein bereinigtes Material</span>';
        // Übungen nur eingeklappt und je Arbeitsblatt in einer Zeile: pro Blatt oft Dutzende Titel,
        // die sonst das Material verdrängen. Die Gruppierung kommt vom Manifest (`gruppe`).
        const liste = stunde.uebungen || [];
        const pflicht = liste.filter(u => u.pflicht).length;
        const gruppen = new Map();
        liste.forEach(u => {
          const name = u.gruppe || 'Weitere Übungen';
          if (!gruppen.has(name)) gruppen.set(name, []);
          gruppen.get(name).push(u);
        });
        const uebungen = liste.length
          ? `<details class="om-uebungen"><summary>${liste.length === 1 ? '1 Übung' : `${liste.length} Übungen`}${pflicht ? ` (${pflicht} Pflicht)` : ''}</summary>
              ${[...gruppen].map(([name, items]) => `<div><strong>${esc(name)}</strong> (${items.length}): ${
                items.map(u => `${esc(u.titel.replace(/^Nr\.\s*/, ''))}${u.pflicht ? '★' : ''}`).join(', ')}</div>`).join('')}</details>` : '';
        const loesungen = loesungenInfo(stunde);
        const frei = bis && stunde.datum <= bis;
        const hatLoesungen = (stunde.loesungen_online || 0) + (stunde.loesungen_privat || 0) > 0;
        const knopf = editable && hatLoesungen && !(bis && stunde.datum <= bis)
          ? `<button type="button" class="om-mark" data-om-bis="${esc(stunde.datum)}">Lösungen bis hier freigeben</button>` : '';
        return `<li class="${frei ? 'om-frei' : ''}">
          <div class="om-row-head"><strong>${datum(stunde.datum)}</strong>${stunde.lerngruppe ? ` · ${esc(stunde.lerngruppe)}` : ''}</div>
          <div>${esc(stunde.titel)}</div>
          <div class="om-row-meta">${material} · fällig ${datum(stunde.due)}</div>
          ${uebungen}
          ${loesungen || knopf ? `<div class="om-row-meta">${loesungen}${knopf}</div>` : ''}
        </li>`;
      }

      // Liste mit Trennlinie hinter der letzten freigegebenen Stunde.
      function stundenListe(data, editable) {
        const bis = data.loesungen_bis || null;
        const rows = [];
        data.stunden.forEach((s, i) => {
          rows.push(stunde(s, bis, editable));
          const next = data.stunden[i + 1];
          if (bis && s.datum <= bis && (!next || next.datum > bis)) {
            // Die Linie selbst ist der Knopf: Klick nimmt die Freigabe zurück.
            rows.push(`<li class="om-marker">${editable
              ? '<button type="button" class="om-marker-btn" data-om-bis="" title="Klicken, um die Lösungsfreigabe zurückzunehmen">▲ Lösungen bis hier freigegeben</button>'
              : '▲ Lösungen bis hier freigegeben'}</li>`);
          }
        });
        return `<ul class="om-list">${rows.join('')}</ul>`;
      }

      function loesungenKopf(data, editable) {
        if (!editable) return '';
        const bis = data.loesungen_bis;
        return `<p class="om-hint">${bis
          ? `Lösungen werden veröffentlicht für alle Stunden bis einschließlich <strong>${datum(bis)}</strong>; neuere bleiben privat.`
          : 'Lösungen bleiben privat. Mit „Lösungen bis hier freigeben“ an einer Stunde gehen die Lösungen dieser und aller älteren Stunden mit.'}
          Eine Lösung mit <code>online: true</code> geht immer mit, eine mit <code>online: false</code> nie.</p>`;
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
        return '<p class="om-note">Hochladen ist noch nicht eingerichtet. Die Vorschau ist verfügbar.</p>';
      }

      function renderPreview(data) {
        const warn = [];
        warn.push(...(data.link_warnungen || []));
        if (data.not_online.length) warn.push('Nicht zum Online-Stellen freigegeben (online: true fehlt im QMD): ' + data.not_online.join(', '));
        if (data.pdf_probleme?.length) {
          warn.push('„Veröffentlichung prüfen“ baut diese Dateien neu:');
          for (const item of data.pdf_probleme) warn.push(`${item.quelle}: ${item.grund}`);
        } else if (data.missing_pdf.length) warn.push('Freigegeben, aber PDF fehlt oder ist veraltet: ' + data.missing_pdf.join(', '));
        if (data.lizenz_gesperrt.length) warn.push('Lizenz nicht frei und keine bereinigte Datei — Veröffentlichen gesperrt: ' + data.lizenz_gesperrt.join(', '));
        if ((data.uebungen_fehler || []).length) warn.push('Übung wird nicht veröffentlicht: ' + data.uebungen_fehler.join(' · '));
        const warnHtml = warn.length ? `<p class="om-warn">${warn.map(esc).join('<br>')}</p>` : '';
        const klausur = (data.klausur_gesperrt || []).length
          ? `<p class="om-note">Klausuren bleiben immer privat: ${esc(data.klausur_gesperrt.join(', '))}</p>` : '';
        const wartet = data.wartet || [];
        const scoped = data.klasse === 'alle' ? '' : ` in Klasse ${String(data.klasse).replace(/^klasse-/, '')}`;
        const hint = zielHinweis(data.ziel);
        // Die Freigabe gilt je Klasse — ohne gewählte Klasse nur anzeigen.
        const editable = 'loesungen_bis' in data && data.klasse !== 'alle';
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
          ${loesungenKopf(data, editable)}
          ${stundenListe(data, editable)}
          ${renderWartet(wartet)}${klausur}${hint}`;
      }

      function renderReview(data) {
        const label = esc(data.klasse.replace(/^klasse-/, ''));
        const groups = [
          ['neu', data.ziel ? 'Neu online' : 'Zur Veröffentlichung vorgesehen'],
          ['ersetzt', 'Wird ersetzt oder aktualisiert'],
          ['entfaellt', 'Entfällt online'],
          ['dateistand_unbekannt', 'Dateistand älterer Veröffentlichungen unbekannt'],
        ].map(([key, title]) => {
          const items = data.aenderungen[key];
          if (!items.length) return '';
          return `<details class="om-change-group"${key === 'dateistand_unbekannt' ? '' : ' open'}>
            <summary>${title} (${items.length})</summary>
            <ul class="om-list">${items.map(item => `<li>
              <div><strong>${esc(item.art)}</strong> · ${esc(item.titel)}</div>
              <div class="om-row-meta">${[datum(item.datum), esc(item.lerngruppe), esc(item.stunde)].filter(Boolean).join(' · ')}</div>
            </li>`).join('')}</ul>
          </details>`;
        }).join('');
        const note = {
          veroeffentlicht: 'Verglichen mit dem veröffentlichten Stand.',
          leer: 'Für diese Klasse liegt noch kein Online-Stand vor.',
          kein_ziel: 'Kein Upload-Ziel eingerichtet. Der Online-Stand ist daher unbekannt.',
        }[data.stand];
        review.innerHTML = `<section class="om-review">
          <h3 class="om-sub">Veröffentlichung für Klasse ${label}</h3>
          <p class="om-hint">${note}</p>
          ${groups || '<p class="om-hint">Keine Änderungen an Materialien, Lösungen, Übungen oder Förderangeboten.</p>'}
          ${data.ziel ? `<button type="button" class="om-confirm" data-om-confirm>Klasse ${label} jetzt veröffentlichen</button>` : ''}
        </section>`;
        const confirm = review.querySelector('[data-om-confirm]');
        if (confirm) confirm.onclick = () => run(async () => {
          confirm.disabled = true;
          const result = await call('publish', { klasse: data.klasse, revision: data.revision, dry_run: false });
          review.replaceChildren();
          const label = data.klasse.replace(/^klasse-/, '');
          status.textContent = result.release_id
            ? `Klasse ${label} an Classroom übertragen. Release ${result.release_id.slice(0, 12)}.`
            : `Klasse ${label} veröffentlicht.`;
        });
      }

      result.addEventListener('click', event => {
        const button = event.target.closest('[data-om-bis]');
        if (!button) return;
        run(async () => {
          review.replaceChildren();
          const bis = button.dataset.omBis || null;
          await call('loesungen', { klasse: klasse(), bis });
          renderPreview(await call('preview'));
          status.textContent = bis
            ? `Lösungen bis ${datum(bis)} freigegeben. Jetzt die Veröffentlichung prüfen.`
            : 'Lösungsfreigabe zurückgenommen. Jetzt die Veröffentlichung prüfen.';
        });
      });

      previewButton.onclick = () => run(async () => {
        review.replaceChildren();
        renderPreview(await call('preview'));
        status.textContent = '';
      });
      prepareButton.onclick = () => run(async () => {
        review.replaceChildren();
        status.textContent = 'Prüfe Veröffentlichung und aktualisiere bei Bedarf die Dateien …';
        const data = await call('prepare', { klasse: klasse() });
        renderPreview(data.vorschau);
        renderReview(data);
        status.textContent = '';
      });
      classInput.addEventListener('keydown', event => {
        if (event.key === 'Enter') previewButton.click();
      });
      previewButton.click();
    },
  });
}
