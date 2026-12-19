import { $, esc, glyph, leafIcon } from "./ui.js?v=0.6.4";

const waterIcon = glyph('<path d="M12 3c-3.4 4.4-6.5 7.7-6.5 11.5a6.5 6.5 0 0 0 13 0C18.5 10.7 15.4 7.4 12 3Zm-3 12a3 3 0 0 0 3 3"/>');
const photoIcon = glyph('<rect x="3.5" y="5" width="17" height="14" rx="3"/><circle cx="9" cy="10" r="1.5"/><path d="m4 16 4-3 3 2 4-4 5 5"/>');
const noteIcon = glyph('<path d="M6 4h12v16H6zM9 8h6m-6 4h6m-6 4h4"/>');
const monthFormat = new Intl.DateTimeFormat("en-GB", { month: "long", year: "numeric", timeZone: "UTC" });
const weekdayFormat = new Intl.DateTimeFormat("en-GB", { weekday: "short", timeZone: "UTC" });
const dateFormat = new Intl.DateTimeFormat("en-GB", { dateStyle: "full", timeZone: "UTC" });
const journalDate = (iso) => new Date(`${iso}T00:00:00Z`);

function entryType(entry) {
  if (entry.action === "note") return { label: "Note", icon: noteIcon, tone: "note" };
  if (entry.action === "photo") return { label: "Photo", icon: photoIcon, tone: "photo" };
  if (entry.kind === "water") return { label: entry.label, icon: waterIcon, tone: "water" };
  return { label: entry.label || "Care", icon: leafIcon, tone: "care" };
}

function entryImage(entry) {
  const photo = entry.photo || entry.plant_photo;
  if (!photo) return "";
  const image = `<img src="${esc(photo)}" width="64" height="64" alt="" loading="lazy" decoding="async">`;
  return entry.photo
    ? `<a class="journal-image" href="${esc(photo)}" target="_blank" rel="noopener" aria-label="Open photo of ${esc(entry.plant_name)}">${image}</a>`
    : `<span class="journal-image">${image}</span>`;
}

function entryHtml(entry) {
  const { label, icon, tone } = entryType(entry);
  const status = { skip: "Skipped", snooze: "Snoozed" }[entry.action];
  return `<li class="journal-entry">
    <div class="journal-entry-body">
      <span class="journal-mark journal-mark-${tone}">${icon}</span>
      <div class="journal-entry-text">
        <a class="journal-plant" href="#/plant/${entry.plant_id}">
          <span class="journal-action">${esc(label)}${status ? ` <span class="journal-status">${status}</span>` : ""}</span>
          <span class="journal-name">${esc(entry.plant_name)}</span>
        </a>
        ${entry.note ? `<p class="journal-note">${esc(entry.note)}</p>` : ""}
      </div>
    </div>
    ${entryImage(entry)}
  </li>`;
}

function dayHtml(iso) {
  const date = journalDate(iso);
  const key = esc(iso);
  return `<section class="journal-day-group" data-date="${key}" aria-labelledby="journal-day-${key}">
    <h3 class="journal-date" id="journal-day-${key}" aria-label="${esc(dateFormat.format(date))}">
      <time datetime="${key}">
        <span class="journal-day">${date.getUTCDate()}</span>
        <span>${weekdayFormat.format(date)}</span>
      </time>
    </h3>
    <ol class="journal-entries" role="list"></ol>
  </section>`;
}

function appendEntries(months, entries) {
  const days = new Map();
  for (const entry of entries) {
    if (!days.has(entry.date)) days.set(entry.date, []);
    days.get(entry.date).push(entry);
  }
  let firstNewLink = null;
  for (const [date, group] of days) {
    const month = date.slice(0, 7);
    if (months.lastElementChild?.dataset.month !== month) {
      const title = monthFormat.format(journalDate(date));
      months.insertAdjacentHTML("beforeend", `<section class="journal-month" data-month="${esc(month)}" aria-labelledby="journal-${esc(month)}">
        <h2 id="journal-${esc(month)}">${title}</h2><div class="journal-days"></div>
      </section>`);
    }
    const monthDays = $(".journal-days", months.lastElementChild);
    if (monthDays.lastElementChild?.dataset.date !== date) {
      monthDays.insertAdjacentHTML("beforeend", dayHtml(date));
    }
    const list = $("ol", monthDays.lastElementChild);
    const firstNewIndex = list.children.length;
    list.insertAdjacentHTML("beforeend", group.map(entryHtml).join(""));
    firstNewLink ??= $(".journal-plant", list.children[firstNewIndex]);
  }
  return firstNewLink;
}

export function showJournal(view, api, isCurrent) {
  view.innerHTML = `<section class="journal" aria-labelledby="journal-title">
    <header class="pagehead"><h1 id="journal-title">Plant journal</h1></header>
    <div class="journal-months"></div>
    <div class="journal-footer">
      <p class="journal-message muted" role="status">Loading journal…</p>
      <a class="btn" href="#/plants" hidden>Browse plants</a>
      <button type="button" class="journal-more" hidden>Load older entries</button>
    </div>
  </section>`;
  const months = $(".journal-months", view);
  const message = $(".journal-message", view);
  const browse = $(".journal-footer a", view);
  const more = $(".journal-more", view);
  let cursor = null;

  async function load(moveFocus = false) {
    more.disabled = true;
    more.textContent = "Loading…";
    message.textContent = cursor ? "Loading older entries…" : "Loading journal…";
    const query = cursor ? `?${new URLSearchParams(cursor)}` : "";
    try {
      const page = await api(`/api/journal${query}`);
      if (!isCurrent()) return;
      const firstNewLink = appendEntries(months, page.items);
      cursor = page.next_cursor;
      const empty = !months.childElementCount;
      message.textContent = empty ? "Log care or add a photo or note to start your journal." : "";
      browse.hidden = !empty;
      more.hidden = !cursor;
      more.textContent = "Load older entries";
      if (moveFocus) {
        const target = firstNewLink || (empty ? browse : $(".journal-day-group:last-child .journal-entry:last-child .journal-plant", months.lastElementChild));
        target.focus({ preventScroll: true });
      }
    } catch {
      if (!isCurrent()) return;
      message.textContent = cursor ? "Couldn’t load older entries." : "Couldn’t load the journal.";
      more.hidden = false;
      more.textContent = "Try again";
      if (moveFocus) more.focus({ preventScroll: true });
    } finally {
      more.disabled = false;
    }
  }

  more.onclick = () => load(true);
  return load();
}
