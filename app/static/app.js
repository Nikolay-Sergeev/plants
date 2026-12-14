import { renderAuth } from "./auth.js?v=0.6.1";
import { ApiConnectionError, ApiError, api, onSessionExpired } from "./api.js?v=0.6.1";
import { pushOff } from "./push.js?v=0.6.1";
import { beginView, state, viewRevision, wideLayout } from "./session.js?v=0.6.1";
import { renderToday, resetSelection } from "./today.js?v=0.6.1";
import { $, $$, esc, fail } from "./ui.js?v=0.6.1";
import { renderPlant } from "./plant-detail.js?v=0.6.1";
import { renderGraveyard, renderPlants } from "./plants.js?v=0.6.1";
import { closeModal } from "./modal.js?v=0.6.1";
import { showJournal } from "./journal.js?v=0.6.1";
import { setSettingsDisclosures, showSettings } from "./settings.js?v=0.6.1";

function showAuth() { return renderAuth(boot); }
onSessionExpired(showAuth);

async function signOut() {
  await pushOff(api).catch(() => {}); // a shared device shouldn't keep getting the last person's reminders
  await api("/api/logout", { method: "POST", allow401: true });
  state.me = null;
  resetSelection();
  location.hash = "#/";
  showAuth();
}
$("#logout").onclick = () => signOut().catch(fail);

// ---------------------------------------------------------------- routing

function setAppName(name) {
  $("#app-name").textContent = name;
  document.title = name;
}

async function boot() {
  try {
    state.me = await api("/api/me", { allow401: true });
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) return showAuth();
    throw err;
  }
  if (state.me.token_session) {
    // API-token sign-in: limited to what the token API can do, so Settings stays out of reach.
    state.settings = null;
    const status = await api("/api/status");
    setAppName(status.app_name);
  } else {
    state.settings = await api("/api/settings");
    setAppName(state.settings.app_name);
  }
  if (location.pathname === "/login") history.replaceState(history.state, "", `/${location.hash}`);
  $("#top").hidden = false;
  $("#top").classList.toggle("token-session", state.me.token_session === true);
  $("#user-badge").textContent = state.me.username + (state.me.token_session ? " (token)" : "");
  $$(".tab").forEach((t) => { t.hidden = state.me.token_session && t.hasAttribute("data-full-session"); });
  $("#view").innerHTML = '<section class="card" aria-busy="true"><p class="muted">Loading plants...</p></section>';
  route();
}

function routeFor(hash) {
  const plant = hash.match(/^#\/plant\/(\d+)/);
  if (plant) return { tab: "plants", render: () => renderPlant(Number(plant[1])) };
  if (hash === "#/plants/graveyard") return { tab: "plants", render: renderGraveyard };
  if (hash.startsWith("#/plants")) return { tab: "plants", render: renderPlants };
  if (hash === "#/journal" && !state.me.token_session) return { tab: "journal", render: renderJournal };
  if (hash.startsWith("#/settings")) {
    return { tab: "settings", render: () => renderSettings(hash.split("/")[2] || "") };
  }
  return { tab: "today", render: renderToday };
}

const currentHash = () => location.hash || "#/";

function setActiveTab(tab) {
  for (const link of $$(".tab")) {
    const active = link.dataset.tab === tab;
    link.classList.toggle("active", active);
    if (active) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
}

async function route(moveFocus = false) {
  beginView();
  if (!state.me) return;
  closeModal();
  const hash = currentHash();
  const { tab, render } = routeFor(hash);
  if (tab !== "today") {
    resetSelection();
  }
  setActiveTab(tab);
  try {
    await render();
    if (moveFocus && currentHash() === hash) $("#view").focus({ preventScroll: true });
  } catch (err) {
    if (currentHash() !== hash) return;
    if (err instanceof ApiError && err.status === 401) return;
    fail(err);
  }
}

window.addEventListener("hashchange", () => { window.scrollTo(0, 0); route(true); });

function renderJournal() {
  const revision = beginView();
  return showJournal($("#view"), api, () => revision === viewRevision);
}

wideLayout.addEventListener("change", () => {
  setSettingsDisclosures(wideLayout.matches, location.hash.split("/")[2]);
});

async function renderSettings(section) {
  const revision = beginView();
  if (state.me && state.me.token_session) {
    $("#view").innerHTML = `<section class="card stack"><h1 style="margin-top:0">Settings</h1>
      <p class="muted">You're signed in with an API token. This session can only do what the token API can -
      settings, notifications, users, tokens and backups need a username-and-password sign-in.</p></section>`;
    return;
  }
  const admin = state.me.is_admin;
  const [settings, rooms, tokens, users] = await Promise.all([
    api("/api/settings"), api("/api/rooms"), api("/api/tokens"),
    admin ? api("/api/users") : null,
  ]);
  if (revision !== viewRevision) return;
  state.settings = settings;
  showSettings({ settings, rooms, tokens, users, user: state.me }, { expanded: wideLayout.matches, section }, {
    api, refresh: renderSettings, signOut,
    settingsChanged(updated) {
      state.settings = updated;
      setAppName(updated.app_name);
    },
    backupRestored() {
      state.me = null;
      showAuth();
    },
  });
}

if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});

function start() {
  const atLogin = location.pathname === "/login";
  const load = atLogin ? showAuth : boot;
  load().catch((error) => {
    const loginUrl = `/login${location.hash}`;
    if (!atLogin && navigator.onLine && error instanceof ApiConnectionError) {
      // The browser handles certificate errors during a document navigation.
      location.replace(loginUrl);
      return;
    }
    state.me = null;
    $("#top").hidden = true;
    $("#view").innerHTML = `<section class="card auth stack">
      <h1>Can't reach Plants</h1>
      <p>Check your connection to the Plants server and try again.</p>
      <div class="row">
        <button class="primary" id="retry" type="button">Try again</button>
        ${atLogin ? "" : `<a class="btn" href="${esc(loginUrl)}">Open sign-in</a>`}
      </div>
    </section>`;
    $("#retry").onclick = () => {
      $("#view").innerHTML = '<p class="muted" role="status">Loading Plants…</p>';
      start();
    };
  });
}

start();
