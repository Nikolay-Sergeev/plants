import { beginView } from "./session.js?v=0.6.5";
import { closeModal } from "./modal.js?v=0.6.5";
import { $, esc, version } from "./ui.js?v=0.6.5";
import { api } from "./api.js?v=0.6.5";

export async function renderAuth(boot) {
  beginView();
  closeModal();
  $("#top").hidden = true;
  const status = await api("/api/status", { allow401: true });
  const setup = status.setup_required;
  const renderForm = () => {
    $("#view").innerHTML = `
      <form class="card auth stack" id="auth-form">
        <div class="auth-logo"><img src="/static/icon.svg?v=0.6.5" alt="" width="40" height="40">${esc(status.app_name)}</div>
        <h1>${setup ? "Set up Plants" : "Sign in"}</h1>
        ${setup ? '<p class="muted">Create the first account. It becomes the administrator.</p>' : ""}
        <div><label for="username">Username</label><input id="username" name="username" autocomplete="username" ${setup ? "required" : ""}></div>
        <div><label for="password">Password</label><input id="password" name="password" type="password" autocomplete="${setup ? "new-password" : "current-password"}" required ${setup ? 'minlength="8"' : ""}></div>
        <p class="error" id="auth-error" role="alert"></p>
        <button class="primary" type="submit">${setup ? "Create administrator" : "Sign in"}</button>
        <small class="muted">Plants v${esc(version)}</small>
      </form>`;
    $("#auth-form").onsubmit = async (e) => {
      e.preventDefault();
      const username = $("#username").value.trim();
      const password = $("#password").value;
      const body = { username, password };
      const button = $("button[type=submit]", e.currentTarget);
      if (button.disabled) return;
      button.disabled = true;
      button.textContent = setup ? "Creating administrator..." : "Signing in...";
      $("#auth-error").textContent = "";
      try {
        await api(setup ? "/api/setup" : "/api/login", { method: "POST", body, allow401: true });
        await boot();
      } catch (err) {
        const error = $("#auth-error");
        if (error) error.textContent = err.message;
      } finally {
        if (button.isConnected) {
          button.disabled = false;
          button.textContent = setup ? "Create administrator" : "Sign in";
        }
      }
    };
  };
  renderForm();
}
