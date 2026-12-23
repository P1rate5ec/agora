"use client";
import { createContext, useCallback, useContext, useEffect, useSyncExternalStore, type ReactNode } from "react";
import { LANG_EVENT, LANG_KEY, currentLang, setLang, translate, type Lang, type MessageKey, type Vars } from "./lang";

function subscribe(onChange: () => void): () => void {
  const onStorage = (e: StorageEvent) => { if (e.key === null || e.key === LANG_KEY) onChange(); };
  window.addEventListener(LANG_EVENT, onChange);
  window.addEventListener("storage", onStorage);
  return () => {
    window.removeEventListener(LANG_EVENT, onChange);
    window.removeEventListener("storage", onStorage);
  };
}
/** What the server rendered in (the browser's language; English outside the provider), so the hydration pass matches it. A
 * stored choice applies right after. */
const InitialLang = createContext<Lang>("en");

/** The current language, kept in sync across components and tabs. Works with or without I18nProvider. */
export function useLang(): [Lang, (l: Lang) => void] {
  const initial = useContext(InitialLang);
  return [useSyncExternalStore(subscribe, currentLang, () => initial), setLang];
}

export type T = (key: MessageKey, vars?: Vars) => string;

/** `const t = useT(); t("shell.signOut")` */
export function useT(): T {
  const [lang] = useLang();
  return useCallback((key: MessageKey, vars?: Vars) => translate(lang, key, vars), [lang]);
}

/** Keeps <html lang> in step with the chosen language (the root layout's boot script sets it before paint). */
export function I18nProvider({ children, initial = "en" }: { children: ReactNode; initial?: Lang }) {
  return <InitialLang.Provider value={initial}><HtmlLang />{children}</InitialLang.Provider>;
}

function HtmlLang() {
  const [lang] = useLang();
  useEffect(() => { document.documentElement.lang = lang; }, [lang]);
  return null;
}
