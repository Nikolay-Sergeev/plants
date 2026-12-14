import { api } from "./api.js?v=0.6.2";
import { closeModal, openModal } from "./modal.js?v=0.6.2";
import { feature, state } from "./session.js?v=0.6.2";
import { $, $$, esc, toast } from "./ui.js?v=0.6.2";
import { bindKindDefaults, taskRow } from "./task-form.js?v=0.6.2";
import { KINDS, KIND_DAYS } from "./plant-ui.js?v=0.6.2";
import { bindIdentification } from "./identification.js?v=0.6.2";

let libraryCache = null;
async function getLibrary() {
  if (!libraryCache) libraryCache = await api("/api/library");
  return libraryCache;
}

export async function plantForm(p, after) {
  const [rooms, identify] = await Promise.all([
    api("/api/rooms").catch(() => []),
    api("/api/identify").catch(() => ({ configured: false })),
  ]);
  if (!state.me) return;
  const isNew = !p;
  openModal(`<h2>${isNew ? "Add plant" : "Edit plant"}</h2>
    <form id="plant-form">
      <div class="stack" style="margin-bottom:12px"><div><label for="id-photo">Identify from a photo</label>
        ${identify.configured ? `<div class="row">
          <input id="id-photo" type="file" accept="image/*">
          <button type="button" class="small" id="id-go" disabled>Identify</button>
        </div>
        <p class="hint" id="id-hint">A sharp photo of leaves or flowers works best. The photo goes to Pl@ntNet just to identify; it isn't saved.</p>
        <div class="results" id="id-results"></div>` : `<p class="hint" id="id-hint">Photo identification isn't set up on this server.
          ${state.me.is_admin ? "Add PLANTS_PLANTNET_API_KEY to the compose file; see Photo identification in the readme." : "Ask an administrator to add a Pl@ntNet API key."}</p>`}
      </div></div>
      ${isNew ? `<div class="stack" style="margin-bottom:12px"><div><label for="lib">Start from the starter library (optional)</label>
        <select id="lib"><option value="">Blank plant</option></select>
        <p class="hint">Fills in suggested care you can change. Intervals are when to check the soil, not a strict watering schedule.</p></div></div>` : ""}
      ${plantFields(p, rooms)}
      ${isNew ? `<h2>Care tasks</h2><div id="task-rows">${taskRow({ kind: "water", interval_days: 7 })}</div>
        <div class="chips add-kinds" role="group" aria-label="Add a care task">${KINDS.filter(([k]) => k !== "water").map(([k, l]) => `<button type="button" class="chip" data-addkind="${k}">+ ${l}</button>`).join("")}</div>` : ""}
      ${isNew ? `<div class="stack" style="margin-top:12px"><div><label for="f-photo">Photo (optional)</label><input id="f-photo" type="file" accept="image/*"></div></div>` : ""}
      <p class="error" id="form-error"></p>
      <div class="sheet-actions"><button type="button" data-close>Cancel</button><button class="primary" type="submit">${isNew ? "Add plant" : "Save"}</button></div>
    </form>`, (sheet) => {
    const form = $("#plant-form", sheet);
    const bindRm = () => $$("[data-rm]", sheet).forEach((b) => (b.onclick = () => b.closest(".task-edit").remove()));

    if (identify.configured) bindIdentification(sheet, form, isNew, bindRm);
    bindSave(sheet, form, p, after);
    if (isNew) bindStarterTasks(sheet, form, bindRm);
  });
}

function plantFields(p, rooms) {
  return `<div class="form-grid">
        <div><label for="f-name">Name</label><input id="f-name" name="name" required maxlength="80" value="${esc(p?.name)}" placeholder="Kitchen pothos"></div>
        <div><label for="f-species">Species or type</label><input id="f-species" name="species" maxlength="120" value="${esc(p?.species)}" placeholder="From the plant tag"></div>
        <div><label for="f-room">Room</label><input id="f-room" name="room" list="room-list" maxlength="60" value="${esc(p?.room)}" placeholder="Living room">
          <datalist id="room-list">${rooms.map((r) => `<option value="${esc(r.name)}">`).join("")}</datalist></div>
        <div><label for="f-light">Light</label><input id="f-light" name="light" maxlength="120" value="${esc(p?.light)}" placeholder="Bright, indirect"></div>
        <div><label for="f-pot">Pot size</label><input id="f-pot" name="pot_size" maxlength="40" value="${esc(p?.pot_size)}" placeholder='6"'></div>
        <div><label for="f-mat">Pot material</label><input id="f-mat" name="pot_material" maxlength="40" value="${esc(p?.pot_material)}" placeholder="Terracotta"></div>
        <div><label for="f-acq">Acquired</label><input id="f-acq" name="acquired" type="date" value="${esc(p?.acquired)}"></div>
        <div><label>&nbsp;</label><label class="toggle"><input type="checkbox" name="outdoor" ${p?.outdoor ? "checked" : ""}> Outdoor plant</label></div>
        ${feature("plant_info") ? `<div class="full"><label for="f-info">Info</label><textarea id="f-info" name="info" maxlength="4000" placeholder="What this plant is, where it came from, and anything worth remembering">${esc(p?.info)}</textarea></div>` : ""}
        <div class="full"><label for="f-notes">Care notes</label><textarea id="f-notes" name="notes" maxlength="4000">${esc(p?.notes)}</textarea></div>
        <div class="full"><label for="f-src">Care source link (optional)</label><input id="f-src" name="care_source" type="url" maxlength="300" value="${esc(p?.care_source)}" placeholder="https://"></div>
      </div>`;
}

async function bindStarterTasks(sheet, form, bindRm) {
  bindRm();
  $$("[data-addkind]", sheet).forEach((b) => (b.onclick = () => {
    const kind = b.dataset.addkind;
    $("#task-rows").insertAdjacentHTML("beforeend", taskRow({ kind, interval_days: KIND_DAYS[kind] }));
    bindRm();
    bindKindDefaults(sheet);
  }));
  bindKindDefaults(sheet);
  const select = $("#lib", form);
  let lib;
  try {
    lib = await getLibrary();
  } catch {
    select.disabled = true;
    select.nextElementSibling.textContent = "Starter library unavailable. You can still add a plant manually.";
    return;
  }
  if (!form.isConnected) return;
  select.insertAdjacentHTML("beforeend", lib.plants.map((x) => `<option value="${esc(x.key)}">${esc(x.name)} (${esc(x.species)})</option>`).join(""));
  select.onchange = () => {
    const x = lib.plants.find((l) => l.key === select.value);
    if (!x) return;
    if (!form.name.value) form.name.value = x.name;
    form.species.value = x.species;
    form.light.value = x.light;
    form.notes.value = x.care;
    form.care_source.value = x.source;
    const rows = [taskRow({ kind: "water", interval_days: x.water_days })];
    if (x.fertilize_days) rows.push(taskRow({ kind: "fertilize", interval_days: x.fertilize_days }));
    if (x.mist_days) rows.push(taskRow({ kind: "mist", interval_days: x.mist_days }));
    $("#task-rows").innerHTML = rows.join("");
    bindRm();
  };
}

function bindSave(sheet, form, p, after) {
  const isNew = !p;
  form.onsubmit = async (e) => {
    e.preventDefault();
    const body = {
      name: form.name.value, species: form.species.value, room: form.room.value, light: form.light.value,
      pot_size: form.pot_size.value, pot_material: form.pot_material.value, acquired: form.acquired.value || null,
      outdoor: form.outdoor.checked, notes: form.notes.value, care_source: form.care_source.value,
      ...(feature("plant_info") ? { info: form.info.value } : {}),
    };
    if (isNew) {
      body.tasks = $$(".task-edit", sheet).map((r) => ({
        kind: $("[data-f=kind]", r).value,
        interval_days: Number($("[data-f=interval_days]", r).value),
        winter_interval_days: $("[data-f=winter_interval_days]", r).value ? Number($("[data-f=winter_interval_days]", r).value) : null,
        last_done: $("[data-f=last_done]", r).value || null,
      }));
    }
    const submit = $("button[type=submit]", form);
    if (submit.disabled) return;
    submit.disabled = true;
    const file = isNew && $("#f-photo", form).files[0];
    try {
      const saved = await api(isNew ? "/api/plants" : `/api/plants/${p.id}`, { method: isNew ? "POST" : "PUT", body });
      let message = isNew ? "Plant added" : "Saved";
      if (file) {
        const fd = new FormData();
        fd.append("photo", file);
        fd.append("main", "true");
        try {
          await api(`/api/plants/${saved.id}/events`, { method: "POST", form: fd });
        } catch (err) {
          message = `Plant added. Photo upload failed. ${err.message} Retry with Add photo or note.`;
        }
      }
      closeModal();
      toast(message);
      if (isNew) location.hash = `#/plant/${saved.id}`; else after();
    } catch (err) {
      submit.disabled = false;
      $("#form-error", form).textContent = err.message;
    }
  };
}
