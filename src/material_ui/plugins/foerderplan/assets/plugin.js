// Förderplanung: private Diagnoseeingabe, Vorschau und Förderplan-Erzeugung.
export function register(ctx) {
  ctx.views.register({
    id: "foerderplan",
    title: "Förderplanung",
    label: "Förderplan",
    group: "planung",
    icon: "worksheet",
    order: 48,
    mount(section) {
      section.className = "fp-view";
      section.innerHTML = `
        <header>
          <h2>Förderplanung</h2>
          <p class="fp-hint">Erzeugt aus einer Diagnose einen privaten Förderplan unter
            <code>foerderempfehlungen/foerderplaene/</code>. Namen und Ergebnisse bleiben in diesem geschützten Bereich.</p>
        </header>
        <p class="fp-status" role="status" data-fp="status"></p>
        <form class="fp-form" data-fp="form">
          <label>Unterrichtseinheit
            <select name="einheit" required><option value="">wird geladen …</option></select>
          </label>
          <div class="fp-grid">
            <label>Name <input name="name" required autocomplete="off"></label>
            <label>Klasse <input name="klasse" required autocomplete="off"></label>
            <label>Schuljahr <input name="schuljahr" required autocomplete="off" placeholder="2026/27"></label>
            <label>Lehrkraft <input name="lehrkraft" required autocomplete="off"></label>
            <label>Fach <input name="fach" required value="Mathematik" autocomplete="off"></label>
            <label>Datum <input name="datum" required autocomplete="off" placeholder="2026-12-28"></label>
          </div>
          <fieldset class="fp-bausteine" data-fp="bausteine">
            <legend>Förderbedarf (Nummern ankreuzen)</legend>
            <p class="fp-hint" data-fp="bausteine-hinweis">Bitte zuerst eine Einheit wählen.</p>
          </fieldset>
          <label><span><input type="checkbox" name="pdf" checked> PDF mit erzeugen</span></label>
          <div class="fp-actions">
            <button type="submit" data-fp="erzeugen">Förderplan erzeugen</button>
            <button type="button" data-fp="vorschau">Vorschau anzeigen</button>
          </div>
        </form>
        <div class="fp-links" data-fp="links"></div>
        <pre class="fp-preview" data-fp="preview" hidden></pre>`;
      const form = section.querySelector('[data-fp="form"]');
      const select = form.elements.einheit;
      const status = section.querySelector('[data-fp="status"]');
      const links = section.querySelector('[data-fp="links"]');
      const preview = section.querySelector('[data-fp="preview"]');
      const bausteineFeld = section.querySelector('[data-fp="bausteine"]');
      const hinweis = section.querySelector('[data-fp="bausteine-hinweis"]');
      let einheiten = [];
      let geladen = false;

      const datum = () => {
        const jetzt = new Date();
        const zwei = wert => String(wert).padStart(2, "0");
        return `${jetzt.getFullYear()}-${zwei(jetzt.getMonth() + 1)}-${zwei(jetzt.getDate())}`;
      };
      if (!form.elements.datum.value) form.elements.datum.value = datum();

      function fehler(error) {
        status.textContent = error.message || String(error);
        status.classList.add("fp-error");
      }

      function meldung(text) {
        status.textContent = text;
        status.classList.remove("fp-error");
      }

      function payload() {
        const bausteine = {};
        bausteineFeld.querySelectorAll('input[type="checkbox"]:checked').forEach(feld => {
          const code = feld.name.split(":")[1];
          (bausteine[code] ||= []).push(Number(feld.value));
        });
        const data = {};
        for (const feld of form.querySelectorAll("input, select")) {
          if (feld.type === "checkbox" || feld.name === "einheit") continue;
          data[feld.name] = feld.value.trim();
        }
        return { ...data, schema: 1, einheit: select.value, diagnose: bausteine };
      }

      function bausteineZeichnen() {
        bausteineFeld.querySelectorAll(".fp-baustein").forEach(el => el.remove());
        const einheit = einheiten.find(item => item.einheit === select.value);
        if (!einheit) {
          hinweis.hidden = false;
          hinweis.textContent = "Bitte zuerst eine Einheit wählen.";
          return;
        }
        hinweis.hidden = true;
        for (const baustein of einheit.bausteine) {
          const block = document.createElement("div");
          block.className = "fp-baustein";
          const titel = document.createElement("strong");
          titel.textContent = baustein.titel;
          const nummern = document.createElement("div");
          nummern.className = "fp-nummern";
          for (const nummer of baustein.nummern) {
            const label = document.createElement("label");
            const feld = document.createElement("input");
            feld.type = "checkbox";
            feld.name = `baustein:${baustein.code}`;
            feld.value = String(nummer.nummer);
            label.append(feld, document.createTextNode(`Nr. ${nummer.nummer} ${nummer.titel}`));
            nummern.append(label);
          }
          block.append(titel, nummern);
          bausteineFeld.append(block);
        }
      }

      async function laden() {
        if (geladen) return;
        try {
          const antwort = await ctx.api("/api/plugins/foerderplan/einheiten");
          einheiten = antwort.einheiten || [];
          select.replaceChildren(new Option("Bitte wählen …", ""),
            ...einheiten.map(einheit => new Option(`${einheit.titel} (${einheit.einheit})`, einheit.einheit)));
          if (einheiten.length === 1) select.value = einheiten[0].einheit;
          geladen = true;
          bausteineZeichnen();
        } catch (error) {
          select.replaceChildren(new Option("Einheiten konnten nicht geladen werden", ""));
          fehler(error);
        }
      }

      select.addEventListener("change", bausteineZeichnen);
      form.elements.datum.value ||= datum();

      section.querySelector('[data-fp="vorschau"]').addEventListener("click", async () => {
        verstecken();
        try {
          const antwort = await ctx.api("/api/plugins/foerderplan/vorschau", {
            method: "POST", body: JSON.stringify(payload()), timeout: 120000,
          });
          preview.hidden = false;
          preview.textContent = antwort.qmd || "";
          meldung("Vorschau erstellt; es wurde noch nichts gespeichert.");
        } catch (error) {
          fehler(error);
        }
      });

      function verstecken() {
        preview.hidden = true;
        preview.textContent = "";
        links.replaceChildren();
      }

      form.addEventListener("submit", async event => {
        event.preventDefault();
        verstecken();
        const daten = payload();
        daten.pdf = form.elements.pdf.checked;
        meldung("Förderplan wird erzeugt …");
        try {
          const antwort = await ctx.api("/api/plugins/foerderplan/erzeugen", {
            method: "POST", body: JSON.stringify(daten), timeout: 300000,
          });
          const teile = [];
          if (antwort.dateien && antwort.dateien.pdf) {
            const a = document.createElement("a");
            a.href = antwort.dateien.pdf;
            a.textContent = "PDF herunterladen";
            a.setAttribute("download", "");
            links.append(a);
            teile.push(`PDF: ${antwort.pdf}`);
          }
          if (antwort.dateien && antwort.dateien.qmd) {
            const a = document.createElement("a");
            a.href = antwort.dateien.qmd;
            a.textContent = "QMD herunterladen";
            a.setAttribute("download", "");
            links.append(a);
            teile.push(`QMD: ${antwort.qmd}`);
          }
          meldung(`Förderplan gespeichert (${teile.join(" · ")}).`);
        } catch (error) {
          fehler(error);
        }
      });

      laden();
    },
  });
}
