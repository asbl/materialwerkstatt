const deliveryMessages = {
  active: "Automatische Erinnerungen sind aktiv.",
  disabled: "Automatische Erinnerungen sind deaktiviert.",
  window_open: "Automatische Erinnerungen pausieren, solange die Materialwerkstatt geöffnet ist.",
  retry_wait: "Der letzte Sendeversuch ist fehlgeschlagen. Die Zustellung wird automatisch erneut versucht.",
};

function showDeliveryStatus(modal, status) {
  const count = status.sentToday?.length ?? 0;
  const sent = count === 1 ? "Heute wurde eine Erinnerung gesendet."
    : count > 1 ? `Heute wurden ${count} Erinnerungen gesendet.` : "";
  modal.querySelector("[data-delivery-status]").textContent =
    [deliveryMessages[status.deliveryState], sent].filter(Boolean).join(" ");
}

export function register(ctx) {
  ctx.calendar?.registerAction({
    id: "reminders",
    mount({ container }) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "kal-action erinnerungen-button";
      button.textContent = "Erinnerungen";
      button.title = "Desktop-Erinnerungen einstellen";
      button.addEventListener("click", () => openSettings(ctx));
      container.append(button);
      return () => button.remove();
    },
  });
}

async function openSettings(ctx) {
  let modal = document.getElementById("erinnerungenModal");
  if (!modal) {
    modal = document.createElement("div");
    modal.id = "erinnerungenModal";
    modal.className = "modal";
    modal.setAttribute("aria-hidden", "true");
    modal.innerHTML = `<div class="modal-backdrop" data-close></div>
      <section class="modal-panel small-modal" role="dialog" aria-modal="true" aria-labelledby="erinnerungenTitle">
        <header class="modal-header"><strong id="erinnerungenTitle">Desktop-Erinnerungen</strong><button type="button" data-close>Schließen</button></header>
        <form class="template-body">
          <p class="muted" data-delivery-status aria-live="polite"></p>
          <label><input type="checkbox" name="desktopReminders"> Desktop-Erinnerungen aktiv</label>
          <label><input type="checkbox" name="notifyWhenOpen"> Auch bei geöffnetem Fenster erinnern</label>
          <label>Erinnern vor Termin (Minuten) <input name="reminderMinutes" type="number" min="1" max="120" value="15" inputmode="numeric"></label>
          <button type="submit">Speichern</button>
          <button type="button" data-test-notification>Testbenachrichtigung senden</button>
          <p role="status"></p>
        </form>
      </section>`;
    document.body.append(modal);
    modal.querySelectorAll("[data-close]").forEach((button) => { button.onclick = () => ctx.ui.closeModal(modal); });
    const testButton = modal.querySelector("[data-test-notification]");
    testButton.onclick = async () => {
      const status = modal.querySelector("[role=status]");
      testButton.disabled = true;
      status.textContent = "Testbenachrichtigung wird gesendet …";
      try {
        await ctx.api("/api/plugins/erinnerungen/test", { method: "POST" });
        status.textContent = "Der Desktop-Dienst hat die Testbenachrichtigung angenommen.";
      } catch (error) {
        status.textContent = error.message;
      } finally {
        testButton.disabled = false;
      }
    };
    modal.querySelector("form").onsubmit = async (event) => {
      event.preventDefault();
      const form = event.target;
      const status = form.querySelector("[role=status]");
      status.textContent = "";
      try {
        const payload = {
          desktopReminders: form.elements.desktopReminders.checked,
          notifyWhenOpen: form.elements.notifyWhenOpen.checked,
          reminderMinutes: Number(form.elements.reminderMinutes.value) || 15,
        };
        await ctx.api("/api/plugins/erinnerungen/settings", { method: "POST", body: JSON.stringify(payload) });
        status.textContent = "Gespeichert.";
      } catch (error) {
        status.textContent = error.message;
        return;
      }
      try {
        showDeliveryStatus(modal, await ctx.api("/api/plugins/erinnerungen/status"));
      } catch {
        modal.querySelector("[data-delivery-status]").textContent = "Erinnerungsstatus ist vorübergehend nicht verfügbar.";
      }
    };
  }
  try {
    const [settings, status] = await Promise.all([
      ctx.api("/api/plugins/erinnerungen/settings"),
      ctx.api("/api/plugins/erinnerungen/status"),
    ]);
    const form = modal.querySelector("form");
    form.elements.desktopReminders.checked = settings.desktopReminders !== false;
    form.elements.notifyWhenOpen.checked = settings.notifyWhenOpen === true;
    form.elements.reminderMinutes.value = String(settings.reminderMinutes ?? 15);
    form.querySelector("[role=status]").textContent = "";
    showDeliveryStatus(modal, status);
  } catch (error) {
    ctx.ui.setStatus(`Erinnerungen konnten nicht geladen werden: ${error.message}`, "error");
  }
  ctx.ui.openModal(modal, modal.querySelector("input"));
}
