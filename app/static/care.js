import { $, $$, esc, fail, toast } from "./ui.js?v=0.6.1";
import { api } from "./api.js?v=0.6.1";
import { closeModal, openModal } from "./modal.js?v=0.6.1";
import { localToday } from "./plant-ui.js?v=0.6.1";

export function bindCareButtons(root, after) {
  $$('[data-act="done"]', root).forEach((b) => (b.onclick = () => {
    if (b.closest(".due")) {
      const row = b.closest(".due");
      $$(".due-confirm", root).forEach((panel) => { if (panel !== $(".due-confirm", row)) panel.hidden = true; });
      const panel = $(".due-confirm", row);
      panel.hidden = false;
      $("[data-confirm-done]", panel).focus();
      return;
    }
    care(Number(b.dataset.id), "done", {}, after);
  }));
}

export async function care(taskId, action, body, after) {
  const hash = location.hash;
  try {
    await api(`/api/tasks/${taskId}/${action}`, { method: "POST", body });
    toast(action === "done" ? "Logged" : action === "skip" ? "Skipped until next cycle" : `Snoozed ${body.days} day${body.days === 1 ? "" : "s"}`);
    if (location.hash === hash) await after();
  } catch (err) { fail(err); const button = $(`[data-confirm-done="${taskId}"]`); if (button) button.disabled = false; }
}

export async function snoozePlant(plantId, days, after) {
  try {
    const res = await api(`/api/plants/${plantId}/snooze`, { method: "POST", body: { days } });
    toast(`Snoozed ${res.count} task${res.count === 1 ? "" : "s"} for ${days} day${days === 1 ? "" : "s"}`);
    await after();
  } catch (err) { fail(err); }
}

export async function unsnooze(taskId, after) {
  try { await api(`/api/tasks/${taskId}/unsnooze`, { method: "POST" }); toast("Snooze cleared"); await after(); } catch (err) { fail(err); }
}

function absoluteLink(link) {
  return /^https?:\/\//.test(link) ? link : location.origin + link;
}

export async function copyQuickLink(link) {
  const url = absoluteLink(link);
  try {
    await navigator.clipboard.writeText(url);
    toast("Quick link copied. Anyone with it can log this one task.");
  } catch {
    prompt("Copy this quick link. Anyone with it can log this one task.", url);
  }
}

// whole: {plant, name, count} offers "snooze everything due on this plant"; pick(days, all)
export function snoozeMenu(pick, whole = null) {
  openModal(`<h2>Snooze</h2><div class="menu">
      ${whole ? `<label class="toggle"><input type="checkbox" id="snooze-all"> All ${whole.count} due tasks for ${esc(whole.name)}</label>` : ""}
      <button data-days="1">1 day</button><button data-days="3">3 days</button><button data-days="7">7 days</button>
      <div class="row"><input type="number" id="snooze-days" min="1" max="365" placeholder="Custom days" aria-label="Custom days" inputmode="numeric" style="flex:1">
      <button class="primary" id="snooze-custom">Snooze</button></div>
    </div><div class="sheet-actions"><button data-close>Cancel</button></div>`, (sheet) => {
    const all = () => Boolean($("#snooze-all", sheet)?.checked);
    $$("[data-days]", sheet).forEach((b) => (b.onclick = () => { const a = all(); closeModal(); pick(Number(b.dataset.days), a); }));
    $("#snooze-custom", sheet).onclick = () => {
      const d = Number($("#snooze-days", sheet).value);
      if (d >= 1 && d <= 365) { const a = all(); closeModal(); pick(d, a); } else toast("Enter 1 to 365 days");
    };
  });
}

export function logCareModal(taskId, after) {
  openModal(`<h2>Log care</h2><form id="log-form" class="stack">
      <div><label for="log-date">Date</label><input type="date" id="log-date" value="${localToday()}" max="${localToday()}" required></div>
      <div><label for="log-note">Note (optional)</label><textarea id="log-note" maxlength="1000" placeholder="Soil was bone dry, gave it a soak"></textarea></div>
      <div class="sheet-actions"><button type="button" data-close>Cancel</button><button class="primary" type="submit">Save</button></div>
    </form>`, (sheet) => {
    $("#log-form", sheet).onsubmit = (e) => {
      e.preventDefault();
      const body = { date: $("#log-date").value, note: $("#log-note").value };
      closeModal();
      care(taskId, "done", body, after);
    };
  });
}
