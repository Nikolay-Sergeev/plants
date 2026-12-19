import { $, $$, esc } from "./ui.js?v=0.6.3";
import { api } from "./api.js?v=0.6.3";
import { bindKindDefaults, taskRow } from "./task-form.js?v=0.6.3";

export function bindIdentification(sheet, form, isNew, bindRm) {
  const idHintText = "A sharp photo of leaves or flowers works best. The photo goes to Pl@ntNet just to identify; it isn't saved.";
  const file = $("#id-photo", sheet), go = $("#id-go", sheet), hint = $("#id-hint", sheet), results = $("#id-results", sheet);
  file.onchange = () => { go.disabled = !file.files[0]; results.innerHTML = ""; hint.textContent = idHintText; };
  go.onclick = async () => {
    if (!file.files[0]) return;
    go.disabled = true;
    go.textContent = "Identifying…";
    results.innerHTML = "";
    hint.textContent = idHintText;
    try {
      const fd = new FormData();
      fd.append("photo", file.files[0]);
      const res = await api("/api/identify", { method: "POST", form: fd });
      results.innerHTML = res.suggestions.length
        ? res.suggestions.map((s, i) => `<button type="button" data-id-pick="${i}">${s.common ? `<b>${esc(s.common)}</b> · ` : ""}<i>${esc(s.scientific)}</i><span class="muted"> · ${s.score}% match</span></button>`).join("")
        : '<p class="muted">No matches for that photo. Try a closer shot of leaves or flowers.</p>';
      $$("[data-id-pick]", results).forEach((b) => (b.onclick = () => {
        const s = res.suggestions[Number(b.dataset.idPick)];
        form.species.value = s.scientific;
        if (!form.name.value) form.name.value = s.common || s.scientific;
        results.innerHTML = "";
        const c = isNew && s.care;
        if (c) {
          const rows = [taskRow({ kind: "water", interval_days: c.water_days })];
          if (c.fertilize_days) rows.push(taskRow({ kind: "fertilize", interval_days: c.fertilize_days }));
          if (c.mist_days) rows.push(taskRow({ kind: "mist", interval_days: c.mist_days }));
          $("#task-rows").innerHTML = rows.join("");
          bindRm();
          bindKindDefaults(sheet);
          if (c.match === "species") {
            if (!form.light.value) form.light.value = c.light;
            if (!form.notes.value) form.notes.value = c.care;
            if (!form.care_source.value) form.care_source.value = c.source;
          }
          const extra = [c.fertilize_days ? `fertilize every ${c.fertilize_days}` : "", c.mist_days ? `mist every ${c.mist_days}` : ""].filter(Boolean).join(", ");
          hint.textContent = `Filled from ${s.scientific}. Suggested care from the ${c.basis}: check water every ${c.water_days} days${extra ? ", " + extra : ""}. Edit anything before saving.`;
        } else {
          hint.textContent = `Filled from ${s.scientific}. Edit anything before saving.`;
        }
        file.value = "";
        go.disabled = true;
      }));
    } catch (err) { hint.textContent = err.message; }
    go.textContent = "Identify";
    go.disabled = !file.files[0];
  };
}
