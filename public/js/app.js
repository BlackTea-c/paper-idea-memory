// =========================================================
// app.js — entry, view router, modal plumbing
// =========================================================
import { theme } from "./theme.js";
import { initChatView } from "./views/chat.js";
import { openConnectionsModal, closeConnectionsModal } from "./views/connections.js";

// ---------------------------------------------------------------
// Theme first (so there's no flash)
// ---------------------------------------------------------------
await theme.init();

// ---------------------------------------------------------------
// View router
// ---------------------------------------------------------------
const VIEWS = ["chat", "library", "ideas"];

function showView(name) {
  VIEWS.forEach(v => {
    const panel = document.getElementById("view-" + v);
    if (panel) panel.style.display = v === name ? "" : "none";
  });
  document.querySelectorAll(".view-tab").forEach(b => {
    b.classList.toggle("active", b.dataset.view === name);
  });
}

document.querySelectorAll(".view-tab").forEach(b => {
  b.addEventListener("click", () => showView(b.dataset.view));
});

// ---------------------------------------------------------------
// Topbar buttons
// ---------------------------------------------------------------
document.getElementById("btn-theme").addEventListener("click", () => theme.cycle());

document.getElementById("btn-connections")
  .addEventListener("click", () => openConnectionsModal());

document.getElementById("btn-settings").addEventListener("click", () => {
  document.getElementById("modal-settings").classList.add("open");
});

// New-connection button inside the modal
document.getElementById("btn-new-conn")?.addEventListener("click", () => {
  // Scroll to type list so user sees the picker
  document.getElementById("conn-types")?.scrollIntoView({ behavior: "smooth" });
});

// ---------------------------------------------------------------
// Generic modal close
// ---------------------------------------------------------------
document.querySelectorAll("[data-close]").forEach(btn => {
  btn.addEventListener("click", () => {
    btn.closest(".modal")?.classList.remove("open");
  });
});

document.querySelectorAll(".modal").forEach(m => {
  m.addEventListener("click", (e) => {
    if (e.target === m) m.classList.remove("open");
  });
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    document.querySelectorAll(".modal.open").forEach(m => m.classList.remove("open"));
  }
});

// ---------------------------------------------------------------
// Boot
// ---------------------------------------------------------------
await initChatView();
showView("chat");

// If no connections at all, auto-pop the connection modal to guide first-time users.
try {
  const res = await (await fetch("/api/providers/connections")).json();
  if (!res.connections || !res.connections.length) {
    setTimeout(() => openConnectionsModal(), 300);
  }
} catch { /* ignore */ }

// eslint-disable-next-line no-unused-vars
export { closeConnectionsModal };
