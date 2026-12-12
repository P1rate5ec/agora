"use client";
import { Select } from "@/components/kit/Select";
import { useEffect, useState } from "react";
import { useT, type MessageKey } from "@/lib/i18n";

/** "dark" is Agora Dusk (the stored value is kept as "dark" so earlier choices still apply). */
type Theme = "system" | "dark" | "light" | "sumi";
const KEY = "agora.theme";
const THEMES: { id: Theme; label: MessageKey }[] = [
  { id: "system", label: "theme.system" },
  { id: "dark", label: "theme.dusk" },
  { id: "light", label: "theme.light" },
  { id: "sumi", label: "theme.sumi" },
];

/** Reads a stored theme; "dusk" is accepted as Dusk, anything unknown falls back to system. */
export function readTheme(v: string | null): Theme {
  if (v === "dusk") return "dark";
  return THEMES.some((t) => t.id === v) ? (v as Theme) : "system";
}

/** Theme switch (System / Dusk / Light / Sumi); stored locally, applied as <html data-theme>. The root layout
 * applies the stored value before first paint, so there is no flash. `variant="buttons"` is the compact segmented
 * control of the account menu (redesign 2.3): four toggle buttons, the current one pressed. */
export function ThemeToggle({ variant = "select" }: { variant?: "select" | "buttons" }) {
  const t = useT();
  const [theme, setTheme] = useState<Theme | null>(null);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- read saved preference once on mount
    setTheme(readTheme(window.localStorage.getItem(KEY)));
  }, []);
  useEffect(() => {
    if (theme === null) return; // not read yet: leave what the layout applied before paint
    const root = document.documentElement;
    if (theme === "system") root.removeAttribute("data-theme");
    else root.setAttribute("data-theme", theme);
    window.localStorage.setItem(KEY, theme);
  }, [theme]);
  if (variant === "buttons") {
    const current = theme ?? "system";
    return (
      <div className="theme-seg" role="group" aria-label={t("theme.label")}>
        {THEMES.map((th) => (
          <button key={th.id} type="button" className="theme-seg-btn" aria-pressed={current === th.id} data-theme-id={th.id}
            onClick={() => setTheme(th.id)}>
            <span className="theme-swatch" aria-hidden="true" />{t(th.label)}
          </button>
        ))}
      </div>
    );
  }
  return (
    <div className="field">
      <label htmlFor="theme" className="small">{t("theme.label")}</label>
      <Select id="theme" value={theme ?? "system"} onChange={(v) => setTheme(readTheme(v))} options={THEMES.map((th) => ({ value: String(th.id), label: t(th.label) }))} />
    </div>
  );
}
