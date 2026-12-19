import { $, $$ } from "./ui.js?v=0.6.6";

export function openModal(html, onOpen) {
  const modal = $("#modal");
  const sheet = $("#sheet");
  sheet.innerHTML = html;
  const title = $("h2", sheet);
  title.id = "sheet-title";
  title.tabIndex = -1;
  title.setAttribute("autofocus", "");
  const status = $("#toast");
  status.hidden = true;
  modal.append(status);
  $$("[data-close]", sheet).forEach((b) => (b.onclick = closeModal));
  if (onOpen) onOpen(sheet);
  if (modal.open) title.focus();
  else modal.showModal();
  modal.scrollTop = 0;
}

export function closeModal() {
  const modal = $("#modal");
  if (!modal.open) return;
  modal.close();
  document.body.append($("#toast"));
  $("#sheet").innerHTML = "";
}

$("#modal").addEventListener("click", (e) => { if (e.target.id === "modal") closeModal(); });
$("#modal").addEventListener("cancel", (e) => { e.preventDefault(); closeModal(); });
