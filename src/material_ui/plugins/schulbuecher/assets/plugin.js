import { createReader, bookUrl } from "./reader.js";

export function register(ctx) {
  const icon = (name, local = false) => `<svg class="icon" aria-hidden="true"><use href="${local ? ctx.plugin.iconsHref : "/static/icons.svg"}#${name}"></use></svg>`;
  let shelf;
  let reader;
  let inventory = [];
  let scope = "";
  let loaded = false;
  let generation = 0;
  const collator = new Intl.Collator("de", { numeric: true, sensitivity: "base" });
  const label = (name) => name ? name[0].toLocaleUpperCase("de") + name.slice(1) : "";

  function render() {
    const search = shelf.querySelector("[type=search]").value.toLocaleLowerCase("de").trim();
    const subject = shelf.querySelector("select").value;
    const visible = inventory.filter(book =>
      (!subject || book.subject === subject)
      && `${book.title} ${book.isbn} ${book.subject} ${book.group}`.toLocaleLowerCase("de").includes(search));
    const grid = shelf.querySelector(".sb-grid");
    const count = shelf.querySelector(".sb-count");
    count.textContent = `${visible.length} ${visible.length === 1 ? "Buch" : "Bücher"}`;
    grid.replaceChildren();
    for (const book of visible) {
      const item = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.className = "sb-card";

      const cover = document.createElement("span");
      cover.className = "sb-cover";
      cover.innerHTML = icon("book", true);
      const image = document.createElement("img");
      image.alt = "";
      image.loading = "lazy";
      image.decoding = "async";
      image.src = bookUrl("cover", book);
      image.addEventListener("error", () => { image.hidden = true; });
      cover.append(image);

      const title = document.createElement("strong");
      title.textContent = book.title;
      const meta = document.createElement("span");
      meta.className = "sb-meta";
      meta.textContent = [label(book.subject), label(book.group)].filter(Boolean).join(" · ");
      button.append(cover, title, meta);
      if (book.isbn) {
        const isbn = document.createElement("span");
        isbn.className = "sb-isbn";
        isbn.textContent = `ISBN ${book.isbn}`;
        button.append(isbn);
      }
      button.addEventListener("click", () => { void reader.open(book, scope, button); });
      item.append(button);
      grid.append(item);
    }
    const message = shelf.querySelector(".sb-message");
    message.hidden = visible.length > 0;
    message.textContent = inventory.length
      ? "Für diese Auswahl wurden keine Schulbücher gefunden."
      : "Lege Schulbuch-PDFs im Inhaltsordner unter ressourcen/quellen/<fach>/schulbücher/ ab.";
  }

  async function load() {
    const token = ++generation;
    const message = shelf.querySelector(".sb-message");
    const refresh = shelf.querySelector("[data-sb-refresh]");
    refresh.disabled = true;
    try {
      const data = await ctx.api("/api/plugins/schulbuecher/books");
      if (token !== generation) return;
      inventory = data.books.sort((a, b) => collator.compare(a.title, b.title) || collator.compare(a.id, b.id));
      scope = data.scope;
      const subjects = [...new Set(inventory.map(book => book.subject))].sort(collator.compare);
      const select = shelf.querySelector("select");
      const previous = select.value;
      select.replaceChildren(new Option("Alle Fächer", ""), ...subjects.map(name => new Option(label(name), name)));
      select.value = subjects.includes(previous) ? previous : "";
      loaded = true;
      render();
    } catch (error) {
      if (token !== generation) return;
      message.hidden = false;
      message.textContent = `Schulbücher konnten nicht geladen werden. ${error.message}`;
    } finally {
      if (token === generation) refresh.disabled = false;
    }
  }

  ctx.views.register({
    id: "schulbuecher",
    title: "Schulbücher",
    label: "Bücher",
    group: "material",
    icon: "books",
    replacesWorkspace: true,
    mount(section) {
      shelf = section;
      reader = createReader(ctx.api, icon);
      shelf.innerHTML = `
        <header class="sb-shelf-header">
          <div class="sb-shelf-title"><h1>Schulbücher</h1><p class="sb-count" role="status"></p></div>
          <div class="sb-filters">
            <label class="sb-search">${icon("search", true)}<input type="search" aria-label="Schulbücher suchen" placeholder="Titel oder ISBN suchen" autocomplete="off"></label>
            <select aria-label="Fach"><option value="">Alle Fächer</option></select>
            <button type="button" class="icon-button" data-sb-refresh title="Regal aktualisieren" aria-label="Regal aktualisieren">${icon("refresh")}</button>
          </div>
        </header>
        <p class="sb-message" role="status">Schulbücher werden geladen …</p>
        <ul class="sb-grid" aria-label="Schulbuchregal"></ul>`;
      shelf.querySelector("input").addEventListener("input", () => { if (loaded) render(); });
      shelf.querySelector("select").addEventListener("change", render);
      shelf.querySelector("[data-sb-refresh]").addEventListener("click", load);
    },
    onActivate: () => { if (!loaded) void load(); },
    onRefresh: load,
  });
}
