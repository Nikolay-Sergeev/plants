import { esc, glyph, leafIcon } from "./ui.js?v=0.6.6";
import { state } from "./session.js?v=0.6.6";

export const dropIcon = glyph('<path d="M12 3c-3.4 4.4-6.5 7.7-6.5 11.5a6.5 6.5 0 0 0 13 0C18.5 10.7 15.4 7.4 12 3Zm-3 12a3 3 0 0 0 3 3"/>');
export const addIcon = glyph('<path d="M12 5v14M5 12h14"/>');
export const searchIcon = glyph('<circle cx="10.5" cy="10.5" r="5.5"/><path d="m15 15 4 4"/>');
export const graveIcon = glyph('<path d="M6 20V9a6 6 0 0 1 12 0v11M3 20h18M12 7v7m-3-4h6"/>');
export const moreIcon = glyph('<path d="M5 12h.01m6.99 0h.01m6.99 0h.01" stroke-width="3"/>');
export const doneIcon = glyph('<path d="m5 12 4 4L19 6"/>');
export const selectIcon = glyph('<rect x="4" y="4" width="16" height="16" rx="4"/><path d="m8 12 2.5 2.5L16 9"/>');
export const KINDS = [["water", "Water"], ["fertilize", "Fertilize"], ["mist", "Mist"], ["repot", "Repot"], ["rotate", "Rotate"], ["custom", "Custom"]];
// Starting intervals when a task type is picked; always editable.
export const KIND_DAYS = { water: 7, fertilize: 30, mist: 3, repot: 365, rotate: 7, custom: 14 };

export function localToday() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export function whenText(days) {
  if (days < -1) return `${-days} days overdue`;
  if (days === -1) return "1 day overdue";
  if (days === 0) return "Due today";
  if (days === 1) return "Tomorrow";
  return `In ${days} days`;
}

export function thumb(photo) {
  const inner = photo && !state.me?.token_session ? `<img src="${esc(photo)}" alt="" loading="lazy" decoding="async">` : leafIcon;
  return `<span class="thumb" aria-hidden="true">${inner}</span>`;
}

export function roomPicker(id, rooms, selected) {
  if (rooms.length < 2) return "";
  return `<select class="room-picker" id="${id}" aria-label="Filter by room">
    <option value="">All rooms</option>
    ${rooms.map((r) => `<option value="${esc(r)}" ${r === selected ? "selected" : ""}>${esc(r)}</option>`).join("")}
  </select>`;
}
