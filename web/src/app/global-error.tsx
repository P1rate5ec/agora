"use client";
import { useEffect } from "react";
import "./globals.css";
import { ErrorBody, type ErrorPageProps } from "@/components/ErrorBody";
import { currentLang } from "@/lib/i18n/lang";
import { reportCrash } from "@/lib/crash";

/** The root layout itself failed. This replaces the whole document, so it brings its own styles and sets the stored theme
 * and language again; it uses no provider and no router. */
export default function GlobalError({ error, retry }: ErrorPageProps) {
  useEffect(() => {
    const root = document.documentElement;
    root.lang = currentLang();
    try {
      const t = window.localStorage.getItem("agora.theme");
      const theme = t === "dusk" ? "dark" : t;
      if (theme === "dark" || theme === "light" || theme === "sumi") root.setAttribute("data-theme", theme);
    } catch { /* storage blocked: the default theme */ }
    reportCrash(error, window.location.pathname, null);
  }, [error]);
  return (
    <html lang="en" suppressHydrationWarning>
      <body><ErrorBody error={error} retry={retry} /></body>
    </html>
  );
}
