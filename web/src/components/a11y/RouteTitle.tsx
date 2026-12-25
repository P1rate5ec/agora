"use client";
// Page titles per screen (WCAG 2.4.2). Screens are client components, so the server can only say "Agora"; this names
// the tab after the screen's heading ("Requests · Agora"), which Next's route announcer then reads out. A page that has
// its own server title (the public pages) is left alone.
import { useEffect } from "react";

const BASE = "Agora";

export function RouteTitle() {
  useEffect(() => {
    let mine: string | null = null;
    const name = () => {
      // The last one in <main>: while a screen fades out, the incoming screen's heading comes after it.
      const all = document.querySelectorAll("main h1");
      const h1 = all[all.length - 1]?.textContent?.trim().replace(/\s+/g, " ");
      if (document.title !== BASE && document.title !== mine) return;
      mine = h1 && h1 !== BASE ? `${h1.slice(0, 80)} · ${BASE}` : BASE;
      if (document.title !== mine) document.title = mine;
    };
    name();
    const watch = new MutationObserver(name);
    watch.observe(document.body, { childList: true, subtree: true, characterData: true });
    watch.observe(document.head, { childList: true, subtree: true, characterData: true });
    return () => watch.disconnect();
  }, []);
  return null;
}
