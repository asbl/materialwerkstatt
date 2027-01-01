// Zwei Spalten (Code und Vorschau): Umschalter „nur links / geteilt / nur rechts“ und ein Trenner
// zum Ziehen. Das Raster bestimmt die Anwendung; hier werden nur `data-view` und die
// Variablen `--editor-share` und `--preview-share` gesetzt. Schalter tragen `data-workspace-view`.
export function geteilteAnsicht({ behaelter, schalter, trenner, links, rechts, schmal, schluessel }) {
  let preferredView = null;
  try { preferredView = localStorage.getItem(schluessel); } catch {}
  const anwenden = () => {
    const view = ["edit", "preview", "split"].includes(preferredView) ? preferredView : schmal.matches ? "edit" : "split";
    behaelter.dataset.view = view;
    for (const item of schalter) item.setAttribute("aria-pressed", String(item.dataset.workspaceView === view));
    window.dispatchEvent(new Event("resize"));
  };
  for (const item of schalter) item.addEventListener("click", () => {
    preferredView = item.dataset.workspaceView;
    try { localStorage.setItem(schluessel, preferredView); } catch {}
    anwenden();
  });
  schmal.addEventListener("change", anwenden);

  let previewShare = 50;
  const setShare = (share) => {
    previewShare = Math.min(80, Math.max(20, share));
    behaelter.style.setProperty("--editor-share", `${100 - previewShare}fr`);
    behaelter.style.setProperty("--preview-share", `${previewShare}fr`);
    trenner.setAttribute("aria-valuenow", String(Math.round(previewShare)));
  };
  trenner.addEventListener("pointerdown", (event) => {
    if (event.button !== 0) return;
    event.preventDefault();
    trenner.setPointerCapture(event.pointerId);
    trenner.classList.add("active");
    document.body.classList.add("resizing-preview");
    const startX = event.clientX;
    const startShare = previewShare;
    const width = links.getBoundingClientRect().width + rechts.getBoundingClientRect().width;
    const move = (moveEvent) => setShare(startShare - (moveEvent.clientX - startX) / width * 100);
    const finish = () => {
      trenner.classList.remove("active");
      document.body.classList.remove("resizing-preview");
      trenner.removeEventListener("pointermove", move);
      trenner.removeEventListener("lostpointercapture", finish);
    };
    trenner.addEventListener("pointermove", move);
    trenner.addEventListener("lostpointercapture", finish);
  });
  trenner.addEventListener("keydown", (event) => {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    if (event.key === "Home") setShare(20);
    else if (event.key === "End") setShare(80);
    else setShare(previewShare + (event.key === "ArrowLeft" ? 5 : -5));
  });

  return { anwenden };
}
