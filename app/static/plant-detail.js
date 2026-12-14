import { closeModal, openModal } from "./modal.js?v=0.6.0";
import { $, $$, esc, fail, fmtDate, toast } from "./ui.js?v=0.6.0";
import { plantForm } from "./plant-form.js?v=0.6.0";
import { bindCareButtons, care, copyQuickLink, logCareModal, snoozeMenu, snoozePlant, unsnooze } from "./care.js?v=0.6.0";
import { api } from "./api.js?v=0.6.0";
import { taskForm } from "./task-form.js?v=0.6.0";
import { beginView, feature, state, viewRevision } from "./session.js?v=0.6.0";
import { addIcon, doneIcon, dropIcon, graveIcon, moreIcon, whenText } from "./plant-ui.js?v=0.6.0";
import { growthAge, growthViewer, photoModal } from "./photos.js?v=0.6.0";

function plantActionDialog(title, context, actions) {
  const choices = actions.filter(Boolean);
  openModal(`<h2>${title}</h2><p class="plant-action-context muted">${esc(context)}</p>
    <div class="menu plant-action-list">${choices.map(({ label, danger }) =>
      `<button class="plant-control${danger ? " danger" : ""}">${label}</button>`).join("")}</div>
    <div class="sheet-actions"><button class="plant-control" data-close>Close</button></div>`, (sheet) => {
    $$(".plant-action-list button", sheet).forEach((button, index) => {
      button.onclick = () => { closeModal(); choices[index].run(); };
    });
  });
}

function plantActions(plant, dueNow, limited, after) {
  plantActionDialog("Plant actions", plant.name, [
    { label: "Edit plant", run: () => plantForm(plant, after) },
    !plant.archived_on && dueNow > 0 && {
      label: "Snooze all due tasks",
      run: () => snoozeMenu((days) => snoozePlant(plant.id, days, after)),
    },
    !plant.archived_on && !limited && { label: "Duplicate plant", run: async () => {
      try {
        const copy = await api(`/api/plants/${plant.id}/duplicate`, { method: "POST" });
        toast("Duplicated");
        location.hash = `#/plant/${copy.id}`;
      } catch (err) { fail(err); }
    } },
    !plant.archived_on && !limited && { label: "Move to graveyard", run: () => archivePlantModal(plant, after) },
    !limited && { label: "Delete plant", danger: true, run: async () => {
      if (!confirm(`Delete ${plant.name} and its whole history and photos?`)) return;
      try {
        await api(`/api/plants/${plant.id}`, { method: "DELETE" });
        toast("Plant deleted");
        location.hash = "#/plants";
      } catch (err) { fail(err); }
    } },
  ]);
}

function taskActions(plant, task, dueNow, limited, after) {
  const id = task.id;
  const whole = task.days <= 0 && dueNow > 1 ? { plant: plant.id, name: plant.name, count: dueNow } : null;
  plantActionDialog("Task actions", task.label, [
    { label: "Log with date or note", run: () => logCareModal(id, after) },
    task.snoozed
      ? { label: "Unsnooze", run: () => unsnooze(id, after) }
      : { label: "Snooze", run: () => snoozeMenu((days, all) =>
        all ? snoozePlant(plant.id, days, after) : care(id, "snooze", { days }, after), whole) },
    { label: "Skip this check", run: () => care(id, "skip", {}, after) },
    !limited && { label: "Edit task", run: () => taskForm(plant, task, after) },
    task.quick_links && { label: "Copy quick link", run: () => copyQuickLink(task.quick_links.done) },
  ]);
}

function timelineActions(plant, entry, context, after) {
  plantActionDialog("Timeline entry", context, [
    entry.photo && entry.photo !== plant.photo && { label: "Use as main photo", run: async () => {
      try {
        await api(`/api/plants/${plant.id}/main-photo?event_id=${entry.id}`, { method: "POST" });
        await after();
      } catch (err) { fail(err); }
    } },
    { label: "Delete entry", danger: true, run: async () => {
      if (!confirm("Delete this timeline entry?")) return;
      try {
        await api(`/api/events/${entry.id}`, { method: "DELETE" });
        toast("Entry deleted");
        await after();
      } catch (err) { fail(err); }
    } },
  ]);
}

export async function renderPlant(id) {
  const revision = beginView();
  const limited = state.me && state.me.token_session;
  const [p, events] = await Promise.all([
    api(`/api/plants/${id}`),
    limited ? Promise.resolve([]) : api(`/api/plants/${id}/events`),
  ]);
  if (revision !== viewRevision) return;
  const dueNow = p.tasks.filter((t) => t.days <= 0).length;
  const photos = events.filter((e) => e.photo).sort((a, b) => a.date.localeCompare(b.date) || a.id - b.id);
  $("#view").innerHTML = plantPage(p, events, photos, limited);
  const again = () => renderPlant(id);
  const view = $("#view");
  bindCareButtons(view, again);
  $("#plant-actions", view).onclick = () => plantActions(p, dueNow, limited, again);
  $("#add-photo", view).onclick = () => photoModal(p, again);
  if ($("#add-task", view)) $("#add-task", view).onclick = () => taskForm(p, null, again);
  if ($("#restore-plant", view)) $("#restore-plant", view).onclick = () => archivePlantModal(p, again);
  p.tasks.forEach((task) => {
    const button = $(`[data-task-actions="${task.id}"]`, view);
    if (button) button.onclick = () => taskActions(p, task, dueNow, limited, again);
  });
  $$("[data-growth]", view).forEach((b) => (b.onclick = () => growthViewer(p, photos, Number(b.dataset.growth))));
  events.forEach((entry) => {
    $(`[data-entry-actions="${entry.id}"]`, view).onclick = () =>
      timelineActions(p, entry, `${fmtDate(entry.date)} · ${timelineLabel(entry)}`, again);
  });
}

function plantBackLink(archived) {
  return archived
    ? '<a class="back-link" href="#/plants/graveyard">‹ Graveyard</a>'
    : '<a class="back-link" href="#/plants">‹ All plants</a>';
}

function plantPage(p, events, photos, limited) {
  const photo = !limited && p.photo;
  const archived = Boolean(p.archived_on);
  return `
    <div class="plant-detail">
      ${plantBackLink(archived)}
      <header class="plant-summary ${photo ? "has-photo" : ""}">
        ${photo ? `<img class="plant-cover" src="${esc(photo)}" alt="">` : ""}
        <div class="plant-identity">
          <h1>${esc(p.name)}</h1>
          ${p.species ? `<p class="plant-species">${esc(p.species)}</p>` : ""}
          ${p.room ? `<p class="plant-room muted">${esc(p.room)}</p>` : ""}
          ${archived ? `<p class="graveyard-status">${graveIcon}<span><strong>In the graveyard</strong>
            <span class="muted">Moved ${fmtDate(p.archived_on)} · Care paused</span></span></p>` : ""}
        </div>
        <div class="plant-summary-actions row">
          ${archived && !limited ? '<button class="plant-control primary" id="restore-plant">Restore plant</button>' : ""}
          <button class="plant-control" id="add-photo">${addIcon}Add photo or note</button>
          <button class="plant-control" id="plant-actions" aria-haspopup="dialog">${moreIcon}Plant actions</button>
        </div>
      </header>
      ${archived ? "" : `<section class="card plant-care" aria-labelledby="care-tasks-title">
        <div class="plant-section-heading">
          <h2 id="care-tasks-title">Care tasks</h2>
          <button class="plant-control" id="add-task">${addIcon}Add task</button>
        </div>
        <div id="tasks">${p.tasks.length ? p.tasks.map(plantTaskRow).join("") : '<p class="muted">No care tasks yet.</p>'}</div>
      </section>`}
      <div class="plant-body">
        ${plantDetails(p)}
        ${limited ? "" : `<div class="plant-activity">
          ${feature("growth_timeline") && photos.length ? plantGrowth(photos) : ""}
          ${plantTimeline(p, events)}
        </div>`}
      </div>
    </div>`;
}

function plantTaskRow(task) {
  return `<div class="task" role="group" aria-labelledby="task-name-${task.id}">
    <div class="task-summary">
      <div class="task-heading">
        <b class="task-name" id="task-name-${task.id}">${task.kind === "water" ? dropIcon : ""}${esc(task.label)}</b>
        ${task.snoozed ? `<span class="badge snoozed">Snoozed to ${fmtDate(task.snoozed_until)}</span>`
          : `<span class="status ${task.state}">${whenText(task.days)}</span>`}
      </div>
      <div class="due-meta">${esc(task.reason)} · next ${fmtDate(task.next_due)}</div>
    </div>
    <div class="task-actions row">
      <button class="plant-control primary" data-act="done" data-id="${task.id}">${doneIcon}Done</button>
      <button class="plant-control" data-task-actions="${task.id}" aria-haspopup="dialog"
        aria-label="Task actions for ${esc(task.label)}">${moreIcon}Task actions</button>
    </div>
  </div>`;
}

function plantDetails(plant) {
  const facts = [
    ["Where", plant.outdoor ? "Outdoor" : "Indoor"], ["Light", plant.light],
    ["Pot", [plant.pot_size, plant.pot_material].filter(Boolean).join(", ")],
    ["Acquired", fmtDate(plant.acquired)], ["Added by", plant.added_by],
  ].filter(([, value]) => value);
  return `<section class="card plant-details" aria-labelledby="plant-details-title">
    <h2 id="plant-details-title">Plant details</h2>
    ${plant.notes || plant.care_source ? `<div class="plant-detail-block"><h3>Care notes</h3>
      ${plant.notes ? `<div class="notes">${esc(plant.notes)}</div>` : ""}
      ${plant.care_source ? `<p class="hint plant-source">Source: <a href="${esc(plant.care_source)}" target="_blank" rel="noopener">${esc(plant.care_source.replace(/^https?:\/\//, "").split("/")[0])}</a></p>` : ""}
    </div>` : ""}
    <dl class="facts">${facts.map(([label, value]) => `<div class="fact"><dt>${label}</dt><dd>${esc(value)}</dd></div>`).join("")}</dl>
    ${feature("plant_info") && plant.info ? `<div class="plant-detail-block"><h3>Info</h3><div class="notes">${esc(plant.info)}</div></div>` : ""}
  </section>`;
}

function plantGrowth(photos) {
  return `<section class="card" id="growth" aria-labelledby="growth-title">
    <div class="plant-section-heading">
      <h2 id="growth-title">Growth</h2><span class="muted">${photos.length} photo${photos.length === 1 ? "" : "s"}</span>
    </div>
    <div class="growth-strip">${photos.map((e, i) => `
      <button type="button" class="growth-item" data-growth="${i}" aria-label="Photo from ${fmtDate(e.date)}">
        <img src="${esc(e.photo)}" alt="" loading="lazy">
        <span class="growth-date">${fmtDate(e.date)}</span>
        <span class="growth-age">${growthAge(photos[0].date, e.date, i)}</span>
      </button>`).join("")}</div>
  </section>`;
}

function timelineLabel(entry) {
  const label = { done: "Done", skip: "Skipped", snooze: "Snoozed", photo: "Photo", note: "Note" }[entry.action];
  return entry.action === "photo" || entry.action === "note" ? label : `${entry.label} · ${label}`;
}

function plantTimeline(plant, events) {
  return `<section class="card" aria-labelledby="plant-timeline-title">
    <h2 id="plant-timeline-title">Timeline</h2>
    ${events.length ? `<ul class="timeline">${events.map((entry) => `
      <li><div class="timeline-body">
        <div class="tl-date">${fmtDate(entry.date)}</div>
        <div><b>${esc(timelineLabel(entry))}</b>
          <span class="muted">${entry.user ? "by " + esc(entry.user) : ""}${entry.via ? " via " + esc(entry.via) : ""}</span>
          ${entry.note ? `<div class="notes">${esc(entry.note)}</div>` : ""}
          ${entry.photo ? `<a href="${esc(entry.photo)}" target="_blank" rel="noopener"><img class="tl-photo" src="${esc(entry.photo)}" alt="Photo of ${esc(plant.name)} from ${fmtDate(entry.date)}" loading="lazy"></a>` : ""}
        </div>
      </div>
      <button class="plant-control icon-btn" data-entry-actions="${entry.id}" aria-haspopup="dialog"
        aria-label="Actions for ${esc(timelineLabel(entry))} on ${fmtDate(entry.date)}">${moreIcon}</button></li>`).join("")}</ul>`
      : '<p class="muted">Care you log and photos you add show up here.</p>'}
  </section>`;
}

function archivePlantModal(plant, afterRestore) {
  const archive = !plant.archived_on;
  const hash = location.hash;
  const label = archive ? "Move to graveyard" : "Restore plant";
  const details = archive
    ? "Its photos and history will stay in Plants. Care tasks and reminders will pause."
    : "It will return to your plant list and its existing care schedule will resume.";
  openModal(`<h2>${archive ? "Move" : "Restore"} ${esc(plant.name)}?</h2>
    <p>${details}</p>
    <div class="sheet-actions">
      <button type="button" data-close>Cancel</button>
      <button type="button" class="primary" id="confirm-archive">${label}</button>
    </div>`, (sheet) => {
    const button = $("#confirm-archive", sheet);
    button.onclick = async () => {
      button.disabled = true;
      try {
        await api(`/api/plants/${plant.id}/archive`, { method: "PUT", body: { archived: archive } });
        if (location.hash !== hash) return;
        if (button.isConnected) closeModal();
        toast(archive ? "Moved to graveyard" : "Plant restored");
        if (archive) location.hash = "#/plants/graveyard";
        else await afterRestore();
      } catch (err) {
        button.disabled = false;
        if (location.hash === hash) fail(err);
      }
    };
  });
}
