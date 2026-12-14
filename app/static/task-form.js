import { $, $$, esc, fail, toast } from "./ui.js?v=0.6.2";
import { KINDS, KIND_DAYS, localToday } from "./plant-ui.js?v=0.6.2";
import { closeModal, openModal } from "./modal.js?v=0.6.2";
import { api } from "./api.js?v=0.6.2";

// In the add-plant form, picking a task type fills its usual interval until you type your own.
export function bindKindDefaults(root) {
  $$(".task-edit", root).forEach((r) => {
    const kind = $("[data-f=kind]", r), days = $("[data-f=interval_days]", r);
    if (kind.dataset.bound) return;
    kind.dataset.bound = "1";
    days.addEventListener("input", () => (days.dataset.touched = "1"));
    kind.addEventListener("change", () => { if (!days.dataset.touched) days.value = KIND_DAYS[kind.value]; });
  });
}

export function taskRow(t = {}) {
  return `<div class="task-edit">
    <div class="kind"><label>Task</label><select data-f="kind">${KINDS.map(([k, l]) => `<option value="${k}" ${t.kind === k ? "selected" : ""}>${l}</option>`).join("")}</select></div>
    <div><label>Check every (days)</label><input data-f="interval_days" type="number" min="1" max="730" inputmode="numeric" value="${esc(t.interval_days ?? 7)}" required></div>
    <div><label>Winter (days)</label><input data-f="winter_interval_days" type="number" min="1" max="730" inputmode="numeric" value="${esc(t.winter_interval_days ?? "")}" placeholder="Same"></div>
    <div><label>Last done</label><input data-f="last_done" type="date" max="${localToday()}" value="${esc(t.last_done_new ?? "")}"></div>
    <button type="button" class="icon-btn ghost danger" data-rm aria-label="Remove task">✕</button>
  </div>`;
}

export function taskForm(p, t, after) {
  const isNew = !t;
  openModal(`<h2>${isNew ? "Add task" : "Edit task"} · ${esc(p.name)}</h2>
    <form id="task-form" class="stack">
      <div class="form-grid">
        <div><label for="t-kind">Task</label><select id="t-kind">${KINDS.map(([k, l]) => `<option value="${k}" ${(t?.kind || "fertilize") === k ? "selected" : ""}>${l}</option>`).join("")}</select></div>
        <div><label for="t-label">Custom name (optional)</label><input id="t-label" maxlength="40" value="${esc(t?.custom_label)}" placeholder="Rotate pot"></div>
        <div><label for="t-int">Check every (days)</label><input id="t-int" type="number" min="1" max="730" inputmode="numeric" required value="${esc(t?.interval_days ?? KIND_DAYS[t?.kind || "fertilize"])}"></div>
        <div><label for="t-win">Winter interval (days)</label><input id="t-win" type="number" min="1" max="730" inputmode="numeric" value="${esc(t?.winter_interval_days ?? "")}" placeholder="Use the season setting"></div>
        ${isNew ? `<div><label for="t-last">Last done (optional)</label><input id="t-last" type="date" max="${localToday()}"></div>` : ""}
      </div>
      <p class="hint">Winter months and the default winter stretch are set in Settings. Nothing changes a schedule behind your back.</p>
      <p class="error" id="task-error"></p>
      <div class="sheet-actions">
        ${isNew ? "" : '<button type="button" class="danger" id="t-del">Delete task</button>'}
        <button type="button" data-close>Cancel</button><button class="primary" type="submit">Save</button></div>
    </form>`, (sheet) => {
    if (isNew) {
      let touched = false;
      $("#t-int", sheet).oninput = () => (touched = true);
      $("#t-kind", sheet).onchange = () => { if (!touched) $("#t-int", sheet).value = KIND_DAYS[$("#t-kind", sheet).value]; };
    }
    $("#task-form", sheet).onsubmit = async (e) => {
      e.preventDefault();
      const body = {
        kind: $("#t-kind").value, label: $("#t-label").value, interval_days: Number($("#t-int").value),
        winter_interval_days: $("#t-win").value ? Number($("#t-win").value) : null,
      };
      if (isNew) body.last_done = $("#t-last").value || null;
      try {
        await api(isNew ? `/api/plants/${p.id}/tasks` : `/api/tasks/${t.id}`, { method: isNew ? "POST" : "PUT", body });
        closeModal(); toast("Saved"); after();
      } catch (err) { $("#task-error").textContent = err.message; }
    };
    if (!isNew) $("#t-del", sheet).onclick = async () => {
      if (!confirm("Delete this task? Its history stays in the timeline.")) return;
      try { await api(`/api/tasks/${t.id}`, { method: "DELETE" }); closeModal(); after(); } catch (err) { fail(err); }
    };
  });
}
