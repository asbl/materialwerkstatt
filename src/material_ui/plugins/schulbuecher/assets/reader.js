import { createReadingState } from "./reading-state.js";

const API = "/api/plugins/schulbuecher";

export function bookUrl(resource, book, params = {}) {
  // Die Dateiversion aus dem Regal steht in der Adresse; erst dadurch darf der Browser
  // Cover und Seiten dauerhaft behalten, ohne bei geänderter Datei veraltete Bilder zu zeigen.
  const query = { id: book.id, ...(book.version ? { v: book.version } : {}), ...params };
  return `${API}/${resource}?${new URLSearchParams(query)}`;
}

export function createReader(api, icon) {
  const dialog = document.createElement("dialog");
  dialog.className = "sb-reader";
  dialog.setAttribute("aria-labelledby", "sb-reader-title");
  const button = (action, label, name, local = false) =>
    `<button type="button" data-action="${action}" title="${label}" aria-label="${label}">${icon(name, local)}</button>`;
  dialog.innerHTML = `
    <header class="sb-reader-head">
      <button type="button" data-action="close" autofocus>${icon("chevron-left")} <span>Zum Regal</span></button>
      <h2 id="sb-reader-title"></h2>
      <button type="button" data-action="pdf" aria-pressed="false" title="Original-PDF inline öffnen">${icon("pdf")} <span>PDF öffnen</span></button>
    </header>
    <div class="sb-reader-body">
      <aside class="sb-side" id="sb-reader-side" aria-label="Buchnavigation">
        <div class="sb-side-tabs" role="group" aria-label="Buchnavigation">
          ${button("contents", "Inhalt", "contents", true)}
          ${button("bookmarks", "Lesezeichen", "bookmark", true)}
          ${button("notes", "Notizen", "note")}
        </div>
        <h3 class="sb-side-heading"></h3>
        <div class="sb-side-scroll"></div>
      </aside>
      <div class="sb-viewport"><div class="sb-spread" aria-label="Buchseiten"></div></div>
    </div>
    <div class="sb-pdf" hidden role="region" aria-label="Original-PDF inline">
      <header class="sb-pdf-head">
        <strong data-pdf-title>Original-PDF</strong>
        <a data-pdf-tab target="_blank" rel="noopener" title="Original-PDF in einem neuen Tab öffnen">${icon("pdf")} <span>Neuer Tab</span></a>
        <button type="button" data-action="pdf-close" title="PDF-Ansicht schließen" aria-label="PDF-Ansicht schließen">${icon("close")} <span>Schließen</span></button>
      </header>
      <iframe data-pdf-frame title="Original-PDF inline"></iframe>
    </div>
    <footer class="sb-reader-controls" aria-label="Leseleiste">
      <div class="sb-control-group">
        ${button("sidebar", "Buchnavigation ein- oder ausblenden", "contents", true)}
        ${button("single", "Einzelseite", "file")}
        ${button("double", "Doppelseite", "book", true)}
      </div>
      <form class="sb-control-group sb-page-form" aria-label="Zu Seite springen">
        ${button("prev", "Vorherige Seite", "chevron-left")}
        <label class="sb-page-input"><input aria-label="PDF-Seite" type="number" min="1" step="1" required><span data-page-count></span></label>
        ${button("next", "Nächste Seite", "chevron-right")}
      </form>
      <div class="sb-control-group">
        ${button("mark", "Lesezeichen setzen", "bookmark", true)}
        <select data-zoom aria-label="Zoom" title="Zoom – Strg + Mausrad/Trackpoint zoomt">
          <option value="1">100 %</option><option value="1.25">125 %</option>
          <option value="1.5">150 %</option><option value="2">200 %</option><option value="2.5">250 %</option>
        </select>
        ${button("fullscreen", "Vollbild", "maximize")}
      </div>
    </footer>`;
  document.body.append(dialog);

  const get = selector => dialog.querySelector(selector);
  const control = action => get(`[data-action="${action}"]`);
  const heading = get("h2");
  const spread = get(".sb-spread");
  const viewport = get(".sb-viewport");
  const sidebar = get(".sb-side");
  const sideContent = get(".sb-side-scroll");
  const pageInput = get("input");
  const zoom = get("[data-zoom]");
  const pdfOverlay = get(".sb-pdf");
  const pdfFrame = get("[data-pdf-frame]");
  const pdfTitle = get("[data-pdf-title]");
  const ZOOM_MIN = 0.5;
  const ZOOM_MAX = 3;
  let zoomPersistTimer = null;
  let book;
  let metadata;
  let stored;
  let readingState;
  let opener;
  let pending;
  let page = 1;
  let showSpread = false;
  let panel = "contents";
  let expandedGroups = new Map();
  let chapterTargets = [];
  let groupCounter = 0;
  control("sidebar").setAttribute("aria-controls", sidebar.id);
  control("fullscreen").hidden = !document.fullscreenEnabled;

  function status(message) {
    const paragraph = document.createElement("p");
    paragraph.className = "sb-reader-message";
    paragraph.setAttribute("role", "status");
    paragraph.textContent = message;
    spread.replaceChildren(paragraph);
  }

  function pressed(action, active) {
    control(action).setAttribute("aria-pressed", String(active));
  }

  function pageMarker(number, printed) {
    const marker = document.createElement("small");
    if (printed) {
      const label = document.createElement("span");
      label.className = "sb-printed";
      label.textContent = `S. ${printed}`;
      const pdf = document.createElement("span");
      pdf.textContent = String(number);
      marker.append(label, document.createTextNode(" · "), pdf);
      marker.setAttribute("aria-label", `Gedruckte Seite ${printed}, PDF-Seite ${number}`);
    } else {
      marker.textContent = number;
      marker.setAttribute("aria-label", `PDF-Seite ${number}`);
    }
    return marker;
  }

  function link(label, number, printed = null, extraClass = "") {
    const link = document.createElement("button");
    link.type = "button";
    link.className = `sb-chapter-link${extraClass ? ` ${extraClass}` : ""}`;
    link.dataset.page = number;
    link.dataset.exact = "true";
    const title = document.createElement("span");
    title.className = "sb-chapter-title";
    title.textContent = label;
    link.append(title, pageMarker(number, printed));
    return link;
  }

  function chapterEnd(nodes, index, limit) {
    for (let next = index + 1; next < nodes.length; next += 1) {
      if (nodes[next].page) return Math.max(nodes[index].page ?? 1, Math.min(limit, nodes[next].page - 1));
    }
    return limit;
  }

  function markChapterTarget(button, node, depth, end) {
    delete button.dataset.exact;
    button.dataset.chapter = "true";
    button.dataset.start = node.page ?? 1;
    button.dataset.end = end;
    button.dataset.depth = depth;
    chapterTargets.push(button);
  }

  function outlineList(nodes, depth = 0, path = [], limit = metadata.pages) {
    const list = document.createElement("ul");
    list.className = depth ? "sb-outline-children" : "sb-outline";
    nodes.forEach((node, index) => {
      const item = document.createElement("li");
      const children = node.children ?? [];
      const segment = `${node.title}@${node.page ?? ""}`;
      const nodePath = [...path, segment];
      const key = nodePath.join("/");
      const start = node.page ?? 1;
      const end = chapterEnd(nodes, index, limit);
      if (children.length) {
        const group = document.createElement("div");
        group.className = "sb-outline-group";
        const row = document.createElement("div");
        row.className = "sb-chapter-row";
        const toggle = document.createElement("button");
        toggle.type = "button";
        toggle.className = "sb-outline-toggle";
        toggle.setAttribute("aria-label", `Unterkapitel von ${node.title} ein- oder ausblenden`);
        toggle.setAttribute("aria-expanded", "false");
        const id = `sb-group-${groupCounter++}`;
        toggle.setAttribute("aria-controls", id);
        const childList = outlineList(children, depth + 1, nodePath, end);
        childList.id = id;
        const setOpen = open => {
          childList.hidden = !open;
          toggle.setAttribute("aria-expanded", String(open));
          expandedGroups.set(key, open);
        };
        toggle.addEventListener("click", () => setOpen(childList.hidden));
        const title = link(node.title, node.page, node.printedPage, "sb-chapter-title-button");
        markChapterTarget(title, node, depth, end);
        // Ein Klick auf den Titel springt zum Kapitel und klappt es auf – klappt es
        // aber nie wieder zu, wenn man denselben Titel erneut anklickt.
        title.addEventListener("click", () => setOpen(true));
        row.append(toggle, title);
        group.append(row, childList);
        setOpen(expandedGroups.has(key) ? expandedGroups.get(key) : page >= start && page <= end);
        item.append(group);
      } else {
        const title = link(node.title, node.page, node.printedPage);
        markChapterTarget(title, node, depth, end);
        item.append(title);
      }
      list.append(item);
    });
    return list;
  }

  function editChapters(nodes) {
    const details = document.createElement("details");
    details.className = "sb-edit-chapters";
    const summary = document.createElement("summary");
    summary.textContent = "Kapitel bearbeiten";
    const form = document.createElement("form");
    form.className = "sb-chapter-form";
    const list = document.createElement("div");
    list.className = "sb-chapter-editor";
    list.setAttribute("role", "group");
    list.setAttribute("aria-label", "Kapitel und Unterkapitel");
    const actions = document.createElement("div");
    actions.className = "sb-chapter-edit-actions";
    const hint = document.createElement("p");
    hint.className = "sb-hint";
    hint.textContent = "Kapitel auswählen, dann Unterkapitel hinzufügen, verschieben oder löschen.";
    form.append(list, hint, actions);

    let nextId = 1;
    const firstPage = entries => {
      for (const node of entries) {
        if (node.page) return node.page;
        const found = firstPage(node.children ?? []);
        if (found) return found;
      }
      return null;
    };
    const clone = entries => entries.map(node => ({
      id: nextId++,
      title: node.title,
      page: node.page ?? firstPage(node.children ?? []) ?? 1,
      ...(node.printedPage ? { printedPage: node.printedPage } : {}),
      children: clone(node.children ?? []),
    }));
    let chapters = clone(nodes);
    let selectedId = null;
    const newNode = number => ({ id: nextId++, title: "Neues Kapitel", page: number, children: [] });

    function flattened(entries = chapters, parent = null, depth = 0, out = []) {
      for (const node of entries) {
        out.push({ node, parent, depth });
        flattened(node.children, node, depth + 1, out);
      }
      return out;
    }

    function find(id, entries = chapters) {
      for (const node of entries) {
        if (node.id === id) return { node, siblings: entries };
        const found = find(id, node.children);
        if (found) return found;
      }
      return null;
    }

    function syncActions() {
      const found = selectedId && find(selectedId);
      for (const button of actions.children) {
        const needed = button.dataset.edit === "add" ? true
          : button.dataset.edit === "sub" ? Boolean(found)
            : Boolean(found && (button.dataset.edit !== "up" || found.siblings.indexOf(found.node) > 0)
              && (button.dataset.edit !== "down"
                || found.siblings.indexOf(found.node) < found.siblings.length - 1));
        button.disabled = !needed;
      }
    }

    function select(id) {
      selectedId = id;
      for (const row of list.children) row.dataset.selected = String(Number(row.dataset.id) === id);
      syncActions();
    }

    function renderEditor() {
      list.replaceChildren();
      for (const { node, depth } of flattened()) {
        const row = document.createElement("div");
        row.className = "sb-chapter-edit-row";
        row.dataset.id = node.id;
        row.style.setProperty("--sb-depth", depth);
        row.dataset.selected = String(node.id === selectedId);
        const pageField = document.createElement("input");
        pageField.type = "number";
        pageField.min = "1";
        pageField.max = metadata.pages;
        pageField.value = node.page;
        pageField.setAttribute("aria-label", `PDF-Seite von ${node.title}`);
        pageField.addEventListener("focus", () => select(node.id));
        pageField.addEventListener("input", () => {
          node.page = pageField.valueAsNumber;
          pageField.setCustomValidity("");
          select(node.id);
        });
        const titleField = document.createElement("input");
        titleField.type = "text";
        titleField.maxLength = 120;
        titleField.value = node.title;
        titleField.setAttribute("aria-label", "Kapiteltitel");
        titleField.addEventListener("focus", () => select(node.id));
        titleField.addEventListener("input", () => {
          node.title = titleField.value;
          titleField.setCustomValidity("");
          select(node.id);
        });
        row.append(pageField, titleField);
        row.addEventListener("click", () => select(node.id));
        list.append(row);
      }
      syncActions();
    }

    const action = (name, label, handler) => {
      const button = document.createElement("button");
      button.type = "button";
      button.dataset.edit = name;
      button.textContent = label;
      button.addEventListener("click", handler);
      actions.append(button);
    };
    action("add", "Kapitel hinzufügen", () => {
      const node = newNode(page);
      chapters.push(node);
      renderEditor();
      select(node.id);
      list.lastElementChild.querySelector("input[type=text]").focus();
    });
    action("sub", "Unterkapitel hinzufügen", () => {
      const found = find(selectedId);
      if (!found) return;
      const node = newNode(found.node.page);
      node.title = "Neues Unterkapitel";
      found.node.children.push(node);
      renderEditor();
      select(node.id);
      list.querySelector(`[data-id="${node.id}"] input[type=text]`).focus();
    });
    action("up", "Höher", () => {
      const found = find(selectedId);
      if (!found) return;
      const index = found.siblings.indexOf(found.node);
      [found.siblings[index - 1], found.siblings[index]] = [found.node, found.siblings[index - 1]];
      renderEditor();
      select(found.node.id);
    });
    action("down", "Runter", () => {
      const found = find(selectedId);
      if (!found) return;
      const index = found.siblings.indexOf(found.node);
      [found.siblings[index], found.siblings[index + 1]] = [found.siblings[index + 1], found.node];
      renderEditor();
      select(found.node.id);
    });
    action("delete", "Löschen", () => {
      const found = find(selectedId);
      if (!found) return;
      found.siblings.splice(found.siblings.indexOf(found.node), 1);
      selectedId = null;
      renderEditor();
    });

    const save = document.createElement("button");
    save.type = "submit";
    save.textContent = "Speichern";
    form.append(hint, save);
    if (stored.chapters) {
      const reset = document.createElement("button");
      reset.type = "button";
      reset.textContent = "Automatische Kapitel verwenden";
      reset.addEventListener("click", () => {
        readingState.write("chapters", null);
        renderSide();
        sideContent.querySelector(".sb-edit-chapters summary").focus();
      });
      form.append(reset);
    }
    form.addEventListener("submit", event => {
      event.preventDefault();
      for (const row of list.children) {
        const node = find(Number(row.dataset.id)).node;
        const pageField = row.querySelector("input[type=number]");
        const titleField = row.querySelector("input[type=text]");
        node.page = pageField.valueAsNumber;
        node.title = titleField.value.trim();
        if (!node.title) {
          titleField.setCustomValidity("Gib einen Kapiteltitel ein.");
          titleField.reportValidity();
          return;
        }
        if (!Number.isInteger(node.page) || node.page < 1 || node.page > metadata.pages) {
          pageField.setCustomValidity(`Gib eine PDF-Seite von 1 bis ${metadata.pages} ein.`);
          pageField.reportValidity();
          return;
        }
      }
      const strip = entries => entries
        .map(node => ({
          title: node.title,
          page: node.page,
          ...(node.printedPage ? { printedPage: node.printedPage } : {}),
          children: strip(node.children),
        }))
        .sort((a, b) => a.page - b.page);
      readingState.write("chapters", strip(chapters));
      renderSide();
      sideContent.querySelector(".sb-edit-chapters summary").focus();
    });
    renderEditor();
    if (stored.chapters) select(Number(chapters[0]?.id) || null);
    details.append(summary, form);
    return details;
  }

  function chapterHint(manual) {
    // Nur sagen, was der Leser wissen muss: fehlende Kapitel, geschätzte Kapitel.
    const message = manual?.length ? ""
      : !metadata.outline.length ? "Kein Inhaltsverzeichnis erkannt. Kapitel lassen sich unten ergänzen."
        : metadata.outlineSource === "pdf" || metadata.outlineConfidence === "high" ? ""
          : "Kapitel aus dem erkannten Text geschätzt – bitte prüfen.";
    if (!message) return null;
    const paragraph = document.createElement("p");
    paragraph.className = "sb-hint";
    paragraph.textContent = message;
    return paragraph;
  }

  function renderSide() {
    sideContent.replaceChildren();
    chapterTargets = [];
    groupCounter = 0;
    for (const tab of ["contents", "bookmarks", "notes"]) pressed(tab, panel === tab);
    get(".sb-side-heading").textContent = { contents: "Inhalt", bookmarks: "Lesezeichen", notes: "Notizen" }[panel];
    if (!metadata) return;
    stored = readingState.read();
    if (panel === "contents") {
      const withinBook = entries => entries.flatMap(node => {
        const children = withinBook(node.children ?? []);
        if (!node.page || node.page > metadata.pages) return children;
        return [{ ...node, children }];
      });
      const manual = Array.isArray(stored.chapters) ? withinBook(stored.chapters) : null;
      const nodes = manual ?? metadata.outline;
      sideContent.append(link("Umschlag", 1));
      if (metadata.tocPage) sideContent.append(link("Inhaltsverzeichnis im Buch", metadata.tocPage));
      if (nodes.length) {
        sideContent.append(outlineList(nodes));
      } else {
        const details = document.createElement("details");
        const summary = document.createElement("summary");
        summary.textContent = "Seitenübersicht";
        details.append(summary);
        for (let first = 2; first <= metadata.pages; first += 20) {
          const last = Math.min(metadata.pages, first + 19);
          details.append(link(first === last ? `Seite ${first}` : `Seiten ${first}–${last}`, first));
        }
        if (metadata.pages > 1) sideContent.append(details);
      }
      const hint = chapterHint(manual);
      if (hint) sideContent.append(hint);
      sideContent.append(editChapters(nodes));
    } else if (panel === "bookmarks") {
      const numbers = stored.bookmarks.filter(number => number <= metadata.pages).sort((a, b) => a - b);
      if (!numbers.length) sideContent.textContent = "Noch keine Lesezeichen.";
      for (const number of numbers) sideContent.append(link(`Seite ${number}`, number));
    } else {
      const label = document.createElement("label");
      label.textContent = `Notiz zu PDF-Seite ${page}`;
      const area = document.createElement("textarea");
      area.rows = 5;
      area.maxLength = 5000;
      area.value = stored.notes[page] || "";
      area.placeholder = "Notiz schreiben …";
      const notePage = page;
      area.addEventListener("input", () => {
        readingState.write(`note:${notePage}`, area.value.trim() ? area.value : null);
        stored = readingState.read();
        renderNoteLinks(links);
      });
      label.append(area);
      const links = document.createElement("div");
      sideContent.append(label, links);
      renderNoteLinks(links);
    }
    markCurrent();
  }

  function renderNoteLinks(container) {
    const notes = Object.entries(stored.notes).sort(([a], [b]) => Number(a) - Number(b));
    container.replaceChildren(...notes.filter(([number]) => Number(number) <= metadata.pages)
      .map(([number, text]) => link(text.trim().slice(0, 100), Number(number))));
    markCurrent();
  }

  function markCurrent() {
    for (const target of sideContent.querySelectorAll('[data-exact="true"]')) {
      if (Number(target.dataset.page) === page) target.setAttribute("aria-current", "page");
      else target.removeAttribute("aria-current");
    }
    // Innerhalb eines Kapitels bleibt die Gliederung markiert, auch wenn die
    // aktuelle Seite nicht genau sein Anfang ist. Bei verschachtelten Kapiteln
    // gewinnt das tiefste Kapitel, das die Seite enthält.
    let current = null;
    for (const target of chapterTargets) {
      const inside = page >= Number(target.dataset.start) && page <= Number(target.dataset.end);
      if (inside && (!current || Number(target.dataset.depth) > Number(current.dataset.depth))) current = target;
    }
    for (const target of chapterTargets) {
      if (target === current) target.setAttribute("aria-current", "page");
      else target.removeAttribute("aria-current");
    }
  }

  function visiblePages() {
    if (!showSpread || page === 1) return [page];
    const left = page - page % 2;
    return left < metadata.pages ? [left, left + 1] : [left];
  }

  function setZoom(value) {
    let scale = Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, Number(value) || 1));
    // Nahe an einer Vorgabe einrasten, damit Strg+Scroll wieder exakt 100 % trifft.
    const preset = [...zoom.options].find(item => !item.dataset.custom && Math.abs(Number(item.value) - scale) <= 0.02);
    if (preset) scale = Number(preset.value);
    // Zwischenstufen bekommen eine eigene (als solche markierte) Option; sie wird
    // bei der nächsten Wahl eines Vorgabewerts wieder entfernt.
    for (const option of [...zoom.options]) {
      if (option.dataset.custom && Number(option.value) !== scale) option.remove();
    }
    let option = [...zoom.options].find(item => Number(item.value) === scale);
    if (!option) {
      option = new Option(`${Math.round(scale * 100)} %`, String(scale));
      option.dataset.custom = "true";
      zoom.add(option);
    }
    zoom.value = option.value;
    renderPages();
    // Zoom-Stufe pro Buch merken (gedrosselt), damit das nächste Öffnen sie übernimmt.
    if (readingState) {
      clearTimeout(zoomPersistTimer);
      zoomPersistTimer = setTimeout(() => readingState?.write("zoom", Number(zoom.value)), 400);
    }
  }

  function renderPages() {
    const pages = visiblePages();
    const scale = Number(zoom.value);
    const edge = scale >= 2 ? 3000 : scale > 1 ? 2160 : 1440;
    spread.style.setProperty("--sb-columns", pages.length);
    spread.style.setProperty("--sb-zoom", scale);
    spread.replaceChildren(...pages.map(number => {
      const sheet = document.createElement("div");
      sheet.className = "sb-sheet";
      const image = document.createElement("img");
      image.alt = `PDF-Seite ${number}`;
      image.src = bookUrl(`page/${number}`, book, { edge });
      image.addEventListener("error", () => {
        sheet.classList.add("sb-page-error");
        sheet.textContent = `Seite ${number} konnte nicht geladen werden.`;
      });
      sheet.append(image);
      return sheet;
    }));
    viewport.scrollTo(0, 0);
  }

  function renderPosition() {
    const pages = visiblePages();
    pageInput.value = page;
    get("[data-page-count]").textContent = `/ ${metadata.pages}`;
    control("prev").disabled = page === 1;
    control("next").disabled = pages.at(-1) >= metadata.pages;
    const marked = stored.bookmarks.includes(page);
    pressed("mark", marked);
    control("mark").title = marked ? "Lesezeichen entfernen" : "Lesezeichen setzen";
    control("mark").setAttribute("aria-label", control("mark").title);
    pressed("single", !showSpread);
    pressed("double", showSpread);
  }

  function navigate(number, { force = false, remember = true } = {}) {
    if (!metadata || !Number.isInteger(number)) return;
    const destination = Math.max(1, Math.min(metadata.pages, number));
    const oldSpread = visiblePages()[0];
    page = destination;
    if (remember) readingState.write("page", page);
    stored = readingState.read();
    if (force || visiblePages()[0] !== oldSpread) renderPages();
    renderPosition();
    if (panel === "notes") renderSide();
    else markCurrent();
  }

  function step(direction) {
    if (!metadata || control(direction === 1 ? "next" : "prev").disabled) return;
    const pages = visiblePages();
    navigate(direction === 1 ? pages.at(-1) + 1 : pages[0] - (showSpread && pages[0] > 2 ? 2 : 1));
  }

  function toggleSidebar(show) {
    dialog.classList.toggle("sb-sidebar-open", show);
    dialog.classList.toggle("sb-sidebar-closed", !show);
    control("sidebar").setAttribute("aria-expanded", String(show));
  }

  // Während die PDF-Ansicht offen ist, bleibt der Rest des Readers per inert unerreichbar.
  const pdfCovered = () => [
    dialog.querySelector(".sb-reader-head"),
    dialog.querySelector(".sb-reader-body"),
    dialog.querySelector(".sb-reader-controls"),
  ];

  function openPdf() {
    if (!book) return;
    const href = bookUrl("pdf", book);
    pdfFrame.src = href;
    get("[data-pdf-tab]").href = href;
    pdfTitle.textContent = book.title;
    pdfOverlay.hidden = false;
    for (const part of pdfCovered()) part.inert = true;
    control("pdf").setAttribute("aria-pressed", "true");
    control("pdf-close").focus();
  }

  function closePdf() {
    pdfOverlay.hidden = true;
    pdfFrame.removeAttribute("src");
    for (const part of pdfCovered()) part.inert = false;
    control("pdf").setAttribute("aria-pressed", "false");
    control("pdf").focus();
  }

  dialog.addEventListener("click", event => {
    // Kapitelüberschriften und Links springen zur Seite; der Pfeil daneben klappt nur auf.
    const target = event.target.closest("button, summary[data-page]");
    if (target?.dataset.page) {
      navigate(Number(target.dataset.page));
      if (matchMedia("(max-width: 720px)").matches) {
        toggleSidebar(false);
        control("sidebar").focus();
      }
      return;
    }
    const action = target?.dataset.action;
    if (action === "close") dialog.close();
    if (action === "sidebar") toggleSidebar(control("sidebar").getAttribute("aria-expanded") !== "true");
    // Das Original-PDF öffnet inline in der Buchansicht, nicht in einem neuen Tab.
    if (action === "pdf") openPdf();
    if (action === "pdf-close") closePdf();
    if (!metadata) return;
    if (["contents", "bookmarks", "notes"].includes(action)) {
      panel = action;
      renderSide();
    }
    if (action === "prev" || action === "next") step(action === "next" ? 1 : -1);
    if (action === "single" || action === "double") {
      showSpread = action === "double";
      navigate(page, { force: true, remember: false });
    }
    if (action === "mark") {
      readingState.write(`bookmark:${page}`, control("mark").getAttribute("aria-pressed") !== "true");
      stored = readingState.read();
      renderPosition();
      if (panel === "bookmarks") renderSide();
    }
    if (action === "fullscreen") {
      const result = document.fullscreenElement === dialog ? document.exitFullscreen() : dialog.requestFullscreen?.();
      result?.catch(() => {});
    }
  });
  document.addEventListener("fullscreenchange", () => pressed("fullscreen", document.fullscreenElement === dialog));
  get(".sb-page-form").addEventListener("submit", event => {
    event.preventDefault();
    navigate(pageInput.valueAsNumber);
  });
  zoom.addEventListener("change", () => {
    for (const option of [...zoom.options]) {
      if (option.dataset.custom && option.value !== zoom.value) option.remove();
    }
    renderPages();
  });
  // Strg + Mausrad/Trackpoint (Zwei-Finger-Zoom meldet sich likewise als ctrlKey)
  // zoomt die Seitenansicht; normales Scrollen bleibt Scrollen.
  viewport.addEventListener("wheel", event => {
    if (!event.ctrlKey) return;
    event.preventDefault();
    // deltaMode 1/2 liefern Zeilen statt Pixel; auf Pixeleinheiten normieren.
    const unit = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? 600 : 1;
    setZoom(Number(zoom.value) * Math.exp(-event.deltaY * unit * 0.0016));
  }, { passive: false });
  dialog.addEventListener("keydown", event => {
    event.stopPropagation();
    if (!pdfOverlay.hidden) {
      if (event.key === "Escape") {
        event.preventDefault();
        closePdf();
      }
      return;
    }
    if (event.target.matches("input, textarea, select")) return;
    // Zoom per Tastatur: + und - in Stufen, 0 setzt auf 100 % zurück.
    // Vor der Modifier-Prüfung, weil „+“ auf deutschen Tastaturen Umschalt+# ist.
    if (["+", "="].includes(event.key)) {
      event.preventDefault();
      setZoom(Number(zoom.value) * 1.25);
      return;
    }
    if (event.key === "-") {
      event.preventDefault();
      setZoom(Number(zoom.value) / 1.25);
      return;
    }
    if (event.key === "0") {
      event.preventDefault();
      setZoom(1);
      return;
    }
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    if (["ArrowLeft", "ArrowRight"].includes(event.key)) {
      event.preventDefault();
      step(event.key === "ArrowRight" ? 1 : -1);
    }
  });
  dialog.addEventListener("cancel", event => {
    // Escape schließt zuerst die inline-PDF-Ansicht, nicht gleich das ganze Buch.
    if (!pdfOverlay.hidden) {
      event.preventDefault();
      closePdf();
    }
  });
  dialog.addEventListener("close", () => {
    pending?.abort();
    pending = null;
    clearTimeout(zoomPersistTimer);
    metadata = null;
    spread.replaceChildren();
    pdfOverlay.hidden = true;
    pdfFrame.removeAttribute("src");
    for (const part of pdfCovered()) part.inert = false;
    opener?.focus();
  });

  async function open(selected, scope, trigger) {
    book = selected;
    readingState = createReadingState(book, scope);
    opener = trigger;
    metadata = null;
    page = 1;
    showSpread = false;
    panel = "contents";
    expandedGroups = new Map();
    chapterTargets = [];
    // Zwischenstufen des vorigen Buchs nicht als Vorgabe mitnehmen.
    for (const option of [...zoom.options]) if (option.dataset.custom) option.remove();
    zoom.value = "1";
    control("pdf").setAttribute("aria-pressed", "false");
    heading.textContent = book.title;
    get("[data-pdf-tab]").href = bookUrl("pdf", book);
    pdfOverlay.hidden = true;
    pdfFrame.removeAttribute("src");
    get(".sb-reader-controls").hidden = true;
    sidebar.hidden = true;
    status("Buch wird geladen …");
    dialog.showModal();
    toggleSidebar(!matchMedia("(max-width: 720px)").matches);
    const request = new AbortController();
    pending = request;
    try {
      const data = await api(bookUrl("book", book), { signal: request.signal, timeout: 30000 });
      if (request.signal.aborted) return;
      metadata = data;
      stored = readingState.read();
      pageInput.max = metadata.pages;
      get(".sb-reader-controls").hidden = false;
      sidebar.hidden = false;
      // Gemerkte Zoomstufe des Buchs übernehmen (nur innerhalb der Grenzen).
      const remembered = Number(stored.zoom);
      if (Number.isFinite(remembered) && remembered >= ZOOM_MIN && remembered <= ZOOM_MAX && remembered !== 1) {
        setZoom(remembered);
      }
      navigate(Number.isInteger(stored.page) ? stored.page : 1, { force: true, remember: false });
      renderSide();
    } catch (error) {
      if (!request.signal.aborted) status(`Das Buch konnte nicht geöffnet werden. ${error.message}`);
    }
  }

  return { open };
}
