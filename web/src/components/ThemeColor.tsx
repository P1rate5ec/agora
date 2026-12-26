"use client";
import { usePathname } from "next/navigation";
import { useEffect } from "react";

/** Keeps the browser bar (<meta name="theme-color">) in the page's own background colour: Dusk, light or Sumi, also
 * when the member changes the theme. Before this runs the root layout's two entries follow the device setting. */
export function ThemeColor() {
  const pathname = usePathname();
  useEffect(() => {
    const root = document.documentElement;
    const sync = () => {
      const bg = getComputedStyle(root).getPropertyValue("--bg").trim();
      if (bg) document.querySelectorAll('meta[name="theme-color"]').forEach((m) => m.setAttribute("content", bg));
    };
    sync();
    const watch = new MutationObserver(sync);
    watch.observe(root, { attributes: true, attributeFilter: ["data-theme"] });
    const light = window.matchMedia?.("(prefers-color-scheme: light)");
    light?.addEventListener?.("change", sync);
    return () => { watch.disconnect(); light?.removeEventListener?.("change", sync); };
  }, [pathname]);
  return null;
}
