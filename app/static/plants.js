import { $, esc, fmtDate } from "./ui.js?v=0.6.6";
import { addIcon, graveIcon, roomPicker, searchIcon, thumb } from "./plant-ui.js?v=0.6.6";
import { beginView, viewRevision } from "./session.js?v=0.6.6";
import { api } from "./api.js?v=0.6.6";
import { plantForm } from "./plant-form.js?v=0.6.6";

const filters = { plantRoom: "", search: "" };

function plantCard(plant) {
  const next = plant.next;
  const due = next?.days <= 0
    ? `<span class="due-date ${next.state}">${next.days < 0 ? "Overdue" : "Due today"}</span>` : "";
  const meta = plant.archived_on
    ? `Moved ${fmtDate(plant.archived_on)}` : [esc(plant.room), due].filter(Boolean).join(" · ");
  return `<a class="plant-card" href="#/plant/${plant.id}">${thumb(plant.photo)}
    <div class="pc-body"><div class="pc-name">${esc(plant.name)}</div>
      ${meta ? `<div class="pc-meta muted">${meta}</div>` : ""}
    </div></a>`;
}

function matchingPlants(plants, room, search) {
  const inRoom = room ? plants.filter((plant) => (plant.room || "No room") === room) : plants;
  const query = search.trim().toLowerCase();
  if (!query) return inRoom;
  return inRoom.filter(({ name, species, room }) => [name, species, room].join(" ").toLowerCase().includes(query));
}

export async function renderPlants() {
  const revision = beginView();
  const plants = await api("/api/plants");
  if (revision !== viewRevision) return;
  const rooms = [...new Set(plants.map((p) => p.room || "No room"))].sort();
  if (!rooms.includes(filters.plantRoom)) filters.plantRoom = "";
  $("#view").innerHTML = `
    <header class="pagehead"><h1>Plants</h1>
      <button class="compact-add" id="add-plant" aria-label="Add plant">${addIcon}<span>Add plant</span></button>
    </header>
    <div class="toolbar"><div class="search-field">${searchIcon}<input type="search" id="plant-search" placeholder="Search" value="${esc(filters.search)}" aria-label="Search plants"></div>
      ${roomPicker("plant-room", rooms, filters.plantRoom)}</div>
    <p class="sr-only" id="plant-count" role="status"></p>
    <div class="grid" id="plant-grid"></div>
    <footer class="plants-footer">
      <a class="btn ghost" href="#/plants/graveyard">${graveIcon}Graveyard</a>
    </footer>`;
  const draw = () => {
    const list = matchingPlants(plants, filters.plantRoom, filters.search);
    const total = `${plants.length} plant${plants.length === 1 ? "" : "s"}`;
    $("#plant-count").textContent = list.length === plants.length ? total : `${list.length} of ${total}`;
    $("#plant-grid").innerHTML = list.length ? list.map(plantCard).join("") :
      `<div class="card empty">${plants.length ? "No plants match." : "No plants yet. Add your first one."}</div>`;
  };
  draw();
  $("#plant-search").oninput = (e) => { filters.search = e.target.value; draw(); };
  if ($("#plant-room")) $("#plant-room").onchange = (e) => { filters.plantRoom = e.currentTarget.value; draw(); };
  $("#add-plant").onclick = () => plantForm(null);
}

export async function renderGraveyard() {
  const revision = beginView();
  const plants = await api("/api/plants?archived=true");
  if (revision !== viewRevision) return;
  $("#view").innerHTML = `
    <a class="back-link" href="#/plants">‹ All plants</a>
    <header class="pagehead"><div><h1>Graveyard</h1>
      <p class="muted">Photos and memories of plants you’ve said goodbye to.</p>
    </div></header>
    <div class="graveyard-list">
      ${plants.length ? `<div class="grid">${plants.map(plantCard).join("")}</div>` :
        '<p class="card empty">The graveyard is empty.</p>'}
    </div>`;
}
