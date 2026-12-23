/**
 * When the server fails while rendering a page, Next.js sends an empty document and builds the page in the browser. The
 * root layout's inline scripts are then in the document but never run, so the runtime configuration (which API to call) and
 * the stored theme, language and accessibility choices are missing. The error pages call this first: they then look right,
 * reach the right API, and so does whatever "Try again" brings back.
 */
import { applyA11y, loadA11y } from "@/components/a11y/prefs";
import type { PublicConfig } from "@/lib/config";
import { currentLang } from "@/lib/i18n/lang";

export function restorePage(): void {
  const root = document.documentElement;
  if (!window.__AGORA_CONFIG__) {
    const text = document.getElementById("agora-config")?.textContent ?? "";  // src/app/RuntimeConfig.tsx
    try {
      const json = /^window\.__AGORA_CONFIG__=(\{[\s\S]*\});$/.exec(text)?.[1];
      if (json) window.__AGORA_CONFIG__ = JSON.parse(json) as Partial<PublicConfig>;
    } catch { /* keep the built-in defaults */ }
  }
  root.lang = currentLang();
  try {
    const t = window.localStorage.getItem("agora.theme");
    const theme = t === "dusk" ? "dark" : t;
    if (theme === "dark" || theme === "light" || theme === "sumi") root.setAttribute("data-theme", theme);
  } catch { /* storage blocked: the default theme */ }
  applyA11y(loadA11y());
}
