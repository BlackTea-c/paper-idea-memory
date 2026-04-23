// =========================================================
// theme.js — light / dark / auto theme switching
// =========================================================
import { api } from "./api.js";

const THEMES = ["auto", "light", "dark"];

function applyTheme(theme) {
  document.documentElement.setAttribute("data-theme", theme);
}

function applyDensity(density) {
  document.documentElement.setAttribute("data-density", density);
}

export const theme = {
  current: "auto",
  density: "comfortable",

  async init() {
    try {
      const prefs = await api.getPrefs();
      this.current = prefs.theme || "auto";
      this.density = prefs.chat_density || "comfortable";
    } catch {
      // fall back to defaults — backend might not have written prefs yet
    }
    applyTheme(this.current);
    applyDensity(this.density);
    this._wireRadios(prefsSnapshot => this._persist(prefsSnapshot));
  },

  /** Cycle auto → light → dark → auto */
  cycle() {
    const next = THEMES[(THEMES.indexOf(this.current) + 1) % THEMES.length];
    this.setTheme(next);
  },

  setTheme(theme) {
    this.current = theme;
    applyTheme(theme);
    this._syncRadios();
    this._persist({ theme });
  },

  setDensity(density) {
    this.density = density;
    applyDensity(density);
    this._syncRadios();
    this._persist({ chat_density: density });
  },

  _syncRadios() {
    document.querySelectorAll("#radio-theme input").forEach(r => {
      r.checked = r.value === this.current;
    });
    document.querySelectorAll("#radio-density input").forEach(r => {
      r.checked = r.value === this.density;
    });
  },

  _wireRadios() {
    this._syncRadios();
    document.querySelectorAll("#radio-theme input").forEach(r => {
      r.addEventListener("change", () => this.setTheme(r.value));
    });
    document.querySelectorAll("#radio-density input").forEach(r => {
      r.addEventListener("change", () => this.setDensity(r.value));
    });
  },

  async _persist(patch) {
    try { await api.savePrefs(patch); } catch { /* best-effort */ }
  },
};
