import { localToday, moreIcon, roomPicker, selectIcon, thumb, whenText } from "./plant-ui.js?v=0.6.2";
import { $, $$, chevronIcon, esc, fail, toast } from "./ui.js?v=0.6.2";
import { closeModal, openModal } from "./modal.js?v=0.6.2";
import { bindCareButtons, care, snoozeMenu, snoozePlant } from "./care.js?v=0.6.2";
import { beginView, state, viewRevision, wideLayout } from "./session.js?v=0.6.2";
import { api } from "./api.js?v=0.6.2";
import { weatherHtml } from "./weather.js?v=0.6.2";

const filters = { roomFilter: "", selecting: false, selected: new Set(), upcomingOpen: null, weatherOpen: null };

export function resetSelection() {
  filters.selecting = false;
  filters.selected.clear();
}

function dueRow(i) {
  const sel = filters.selected.has(i.task_id);
  return `<div class="due ${sel ? "sel" : ""}" data-task="${i.task_id}" role="group" aria-labelledby="due-name-${i.task_id}">
    <a class="due-plant" href="#/plant/${i.plant_id}" aria-labelledby="due-name-${i.task_id}" aria-describedby="due-status-${i.task_id}">${thumb(i.photo)}
      <span class="due-main">
        <span class="due-name" id="due-name-${i.task_id}">${esc(i.plant_name)}</span>
        <span class="due-when" id="due-status-${i.task_id}">${esc(i.label)}${i.days !== 0
          ? ` <span class="due-date ${i.state}">· ${whenText(i.days)}</span>` : ""}</span>
      </span>
    </a>
    ${filters.selecting
      ? `<label class="checkwrap"><input class="check" type="checkbox" aria-label="Select ${esc(i.label)} for ${esc(i.plant_name)}" ${sel ? "checked" : ""} data-select="${i.task_id}"></label>`
      : `<div class="due-actions">
        <button class="due-done" data-act="done" data-id="${i.task_id}">Done</button>
        <button class="icon-btn ghost" aria-label="More actions for ${esc(i.plant_name)}" data-care-more="${i.task_id}">${moreIcon}</button>
      </div>`}
    <div class="due-confirm" hidden>
      <span>Log ${esc(i.label)} for ${esc(i.plant_name)}?</span>
      <button class="primary" data-confirm-done="${i.task_id}">Yes, log</button>
      <button data-cancel-done>Cancel</button>
    </div>
  </div>`;
}

function careOptions(item) {
  openModal(`<h2>${esc(item.plant_name)}</h2>
    <p class="care-option-label">${esc(item.label)}</p>
    <p class="muted">${esc([item.room, item.outdoor ? "Outdoor" : "", item.reason].filter(Boolean).join(" · "))}</p>
    ${item.kind === "water" ? '<p class="hint">Check the soil first. Skip if it’s still moist.</p>' : ""}
    <div class="menu care-options">
      <button id="more-snooze">Snooze</button>
      <button id="more-skip">Skip this check</button>
    </div><div class="sheet-actions"><button data-close>Cancel</button></div>`, (sheet) => {
    $("#more-snooze", sheet).onclick = () => {
      const whole = item.plant_due > 1 ? { plant: item.plant_id, name: item.plant_name, count: item.plant_due } : null;
      snoozeMenu((days, all) => all ? snoozePlant(whole.plant, days, renderToday) : care(item.task_id, "snooze", { days }, renderToday), whole);
    };
    $("#more-skip", sheet).onclick = () => { closeModal(); care(item.task_id, "skip", {}, renderToday); };
  });
}

export async function renderToday() {
  const revision = beginView();
  // Weather loads independently so it cannot delay the care list.
  const weather = api("/api/weather", { allow401: true })
    .catch(() => ({ error: "Weather unavailable right now." }));
  const due = await api("/api/due?days=7");
  if (revision !== viewRevision || !state.me) return;
  const rooms = [...new Set(due.items.map((i) => i.room || "No room"))].sort();
  if (!rooms.includes(filters.roomFilter)) filters.roomFilter = "";
  const dueByPlant = new Map();
  due.items.forEach((i) => {
    if (i.days <= 0) dueByPlant.set(i.plant_id, (dueByPlant.get(i.plant_id) || 0) + 1);
  });
  const dateLabel = new Intl.DateTimeFormat(undefined, { weekday: "long", month: "long", day: "numeric" }).format(new Date());
  $("#view").innerHTML = `
    <header class="pagehead"><div><h1>Today</h1><p class="today-date"><time datetime="${localToday()}">${esc(dateLabel)}</time></p></div></header>
    <div class="care-toolbar" id="care-controls"></div>
    <div class="today-layout">
      <div id="care-list"></div>
      <section class="disclosure weather" id="weather" aria-busy="true"><div class="weather-loading muted">Loading weather...</div></section>
    </div>`;
  drawCare(due.items, rooms, dueByPlant);
  weather.then((result) => {
    if (revision !== viewRevision || !state.me) return;
    $("#weather").outerHTML = weatherHtml(result, {
      open: filters.weatherOpen ?? wideLayout.matches,
      canConfigure: state.me.is_admin && !state.me.token_session,
    });
    $("#weather summary").onclick = () => { filters.weatherOpen = !$("#weather").open; };
  });
}

function drawCare(allItems, rooms, dueByPlant) {
  const root = $("#care-list");
  const items = allItems.filter((i) => !filters.roomFilter || (i.room || "No room") === filters.roomFilter);
  const overdue = items.filter((i) => i.state === "overdue");
  const today = items.filter((i) => i.state === "today");
  const upcoming = items.filter((i) => i.state === "upcoming");
  const visible = new Set(items.map((i) => i.task_id));
  filters.selected = new Set([...filters.selected].filter((id) => visible.has(id)));
  const list = (entries) => `
    ${filters.selecting && entries.length > 1 ? '<button type="button" class="small ghost select-all" data-selectgroup>Select all</button>' : ""}
    <div class="due-list">${entries.map(dueRow).join("")}</div>`;
  $("#care-controls").innerHTML = `
    ${roomPicker("today-room", rooms, filters.roomFilter)}
    ${items.length ? `<button type="button" class="small care-select" id="select-care">
      ${selectIcon}${filters.selecting ? "Cancel selection" : "Select tasks"}
    </button>` : ""}
    ${overdue.length || today.length ? "" : `<p class="care-empty muted">${filters.roomFilter ? "Nothing due today in this room." : "You're caught up for today."}</p>`}`;
  root.hidden = !items.length;
  root.innerHTML = `
    ${[[overdue, "Overdue"], [today, "Due today"]].map(([entries, title]) => entries.length ? `
      <section class="disclosure care-group"><h2 class="section-title">${title} <span class="section-count">${entries.length}</span></h2>${list(entries)}</section>` : "").join("")}
    ${upcoming.length ? `<details class="disclosure upcoming" id="upcoming" ${(filters.upcomingOpen ?? wideLayout.matches) ? "open" : ""}>
      <summary><span>Next 7 days</span><span class="disclosure-meta muted">${upcoming.length}</span>${chevronIcon}</summary>${list(upcoming)}
    </details>` : ""}
    <div class="batchbar" id="batchbar" hidden>
      <b id="batch-count" role="status"></b>
      <button class="primary" data-batch="done">Done</button>
      <button data-batch="snooze">Snooze</button>
      <button data-batch="skip">Skip</button>
      <button class="ghost" id="clear-care">Clear</button>
      <span class="batch-confirm" hidden><span>Log <span id="batch-confirm-count"></span> selected?</span>
        <button class="primary" data-batch-confirm>Yes, log</button>
        <button data-batch-cancel>Cancel</button>
      </span>
    </div>`;

  bindTodayControls(root, items, dueByPlant, () => drawCare(allItems, rooms, dueByPlant));
}

function bindTodayControls(root, items, dueByPlant, render) {

  const redraw = (focus) => {
    filters.selected.clear();
    render();
    $(focus)?.focus({ preventScroll: true });
  };
  if ($("#today-room")) $("#today-room").onchange = (e) => {
    filters.roomFilter = e.currentTarget.value;
    redraw("#today-room");
  };
  if ($("#select-care")) $("#select-care").onclick = () => {
    filters.selecting = !filters.selecting;
    redraw("#select-care");
  };
  const upcomingSection = $("#upcoming");
  if (upcomingSection) {
    $("summary", upcomingSection).onclick = () => { filters.upcomingOpen = !upcomingSection.open; };
    upcomingSection.ontoggle = () => {
      if (upcomingSection.open || !filters.selecting) return;
      $$("[data-select]:checked", upcomingSection).forEach((cb) => {
        cb.checked = false;
        filters.selected.delete(Number(cb.dataset.select));
        cb.closest(".due").classList.remove("sel");
      });
      updateBatchBar();
    };
  }
  $$(".due [data-select]", root).forEach((cb) => (cb.onchange = () => {
    const id = Number(cb.dataset.select);
    cb.checked ? filters.selected.add(id) : filters.selected.delete(id);
    cb.closest(".due").classList.toggle("sel", cb.checked);
    updateBatchBar();
  }));
  $$("[data-selectgroup]", root).forEach((b) => (b.onclick = () => {
    $$("[data-select]", b.nextElementSibling).forEach((cb) => {
      cb.checked = true;
      filters.selected.add(Number(cb.dataset.select));
      cb.closest(".due").classList.add("sel");
    });
    updateBatchBar();
  }));
  $$("[data-care-more]", root).forEach((button) => (button.onclick = () => {
    const item = items.find((i) => i.task_id === Number(button.dataset.careMore));
    careOptions({ ...item, plant_due: dueByPlant.get(item.plant_id) || 0 });
  }));
  bindCareButtons(root, renderToday);
  $("#clear-care").onclick = () => redraw("#select-care");
  $$("[data-batch]", root).forEach((b) => (b.onclick = () => batchAction(b.dataset.batch)));
  $$("[data-confirm-done]", root).forEach((b) => (b.onclick = () => {
    b.disabled = true;
    care(Number(b.dataset.confirmDone), "done", {}, renderToday);
  }));
  $$("[data-cancel-done]", root).forEach((b) => (b.onclick = () => {
    const row = b.closest(".due");
    $(".due-confirm", row).hidden = true;
    $(".due-done", row).focus();
  }));
  $("[data-batch-confirm]", root).onclick = (e) => {
    e.currentTarget.disabled = true;
    batchAction("done", true);
  };
  $("[data-batch-cancel]", root).onclick = () => {
    $(".batch-confirm").hidden = true;
    $("[data-batch=done]").focus();
  };
  updateBatchBar();
}

function updateBatchBar() {
  const bar = $("#batchbar");
  if (!bar) return;
  bar.hidden = filters.selected.size === 0;
  $("#batch-count").textContent = `${filters.selected.size} selected`;
  $("#batch-confirm-count").textContent = filters.selected.size;
  $(".batch-confirm").hidden = true;
}

async function batchAction(action, confirmed = false) {
  if (action === "done" && !confirmed) {
    $("#batch-confirm-count").textContent = filters.selected.size;
    $(".batch-confirm").hidden = false;
    $("[data-batch-confirm]").focus();
    return;
  }
  const ids = [...filters.selected];
  const hash = location.hash;
  const run = async (extra = {}) => {
    try {
      await api("/api/care/batch", { method: "POST", body: { task_ids: ids, action, ...extra } });
      filters.selected.clear();
      filters.selecting = false;
      toast(`${ids.length} marked ${action === "done" ? "done" : action === "skip" ? "skipped" : "snoozed"}`);
      if (location.hash === hash) await renderToday();
    } catch (err) {
      fail(err);
      const button = $("[data-batch-confirm]");
      if (button) button.disabled = false;
    }
  };
  if (action === "snooze") return snoozeMenu((days) => run({ days }));
  run();
}

wideLayout.addEventListener("change", () => {
  const upcoming = $("#upcoming");
  if (upcoming) upcoming.open = filters.upcomingOpen ?? wideLayout.matches;
  const weather = $("details#weather");
  if (weather) weather.open = filters.weatherOpen ?? wideLayout.matches;
});
