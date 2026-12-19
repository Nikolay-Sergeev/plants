import { $, esc, fmtDate, toast } from "./ui.js?v=0.6.3";
import { closeModal, openModal } from "./modal.js?v=0.6.3";
import { localToday } from "./plant-ui.js?v=0.6.3";
import { api } from "./api.js?v=0.6.3";

function isoDays(a, b) {
  const [y1, m1, d1] = a.split("-").map(Number);
  const [y2, m2, d2] = b.split("-").map(Number);
  return Math.round((Date.UTC(y2, m2 - 1, d2) - Date.UTC(y1, m1 - 1, d1)) / 86400000);
}

export function growthAge(first, date, index) {
  if (index === 0) return "First photo";
  const d = isoDays(first, date);
  if (d < 1) return "Same day";
  if (d < 60) return `+${d} day${d === 1 ? "" : "s"}`;
  if (d < 730) return `+${Math.round(d / 30.44)} months`;
  return `+${(d / 365.25).toFixed(1)} years`;
}

export function growthViewer(p, photos, start) {
  let i = start;
  const draw = (sheet) => {
    const e = photos[i];
    $("#gv-body", sheet).innerHTML = `<img class="gv-photo" src="${esc(e.photo)}" alt="${esc(p.name)} on ${fmtDate(e.date)}">
      <p><b>${fmtDate(e.date)}</b> · ${growthAge(photos[0].date, e.date, i)} <span class="muted">(${i + 1} of ${photos.length})</span></p>
      ${e.note ? `<div class="notes">${esc(e.note)}</div>` : ""}`;
    $("#gv-prev", sheet).disabled = i === 0;
    $("#gv-next", sheet).disabled = i === photos.length - 1;
  };
  openModal(`<h2>Growth · ${esc(p.name)}</h2><div id="gv-body"></div>
    <div class="sheet-actions"><button id="gv-prev">← Older</button><button id="gv-next">Newer →</button><button data-close>Close</button></div>`, (sheet) => {
    $("#gv-prev", sheet).onclick = () => { if (i > 0) { i--; draw(sheet); } };
    $("#gv-next", sheet).onclick = () => { if (i < photos.length - 1) { i++; draw(sheet); } };
    draw(sheet);
  });
}

export function photoModal(p, after) {
  openModal(`<h2>Add to timeline · ${esc(p.name)}</h2>
    <form id="photo-form" class="stack">
      <div><label for="ph-file">Photo</label><input id="ph-file" type="file" accept="image/*"></div>
      <div><label for="ph-note">Note</label><textarea id="ph-note" maxlength="1000" placeholder="New leaf unfurling"></textarea></div>
      <div><label for="ph-date">Date</label><input id="ph-date" type="date" value="${localToday()}" max="${localToday()}"></div>
      <label class="toggle"><input type="checkbox" id="ph-main" ${p.photo ? "" : "checked"}> Use as main photo</label>
      <p class="error" id="ph-error"></p>
      <div class="sheet-actions"><button type="button" data-close>Cancel</button><button class="primary" type="submit">Save</button></div>
    </form>`, (sheet) => {
    $("#photo-form", sheet).onsubmit = async (e) => {
      e.preventDefault();
      const fd = new FormData();
      const file = $("#ph-file").files[0];
      if (file) fd.append("photo", file);
      fd.append("note", $("#ph-note").value);
      fd.append("date", $("#ph-date").value);
      fd.append("main", $("#ph-main").checked ? "true" : "false");
      try { await api(`/api/plants/${p.id}/events`, { method: "POST", form: fd }); closeModal(); toast("Added"); after(); }
      catch (err) { $("#ph-error").textContent = err.message; }
    };
  });
}
