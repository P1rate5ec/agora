"use client";
import { useEffect, useRef, useState } from "react";
import { prefersReducedMotion } from "../kit";
import { Glyph } from "../Glyph";
import type { GlyphName } from "@/lib/glyphs";

export interface SettingsGroup { id: string; label: string; glyph: GlyphName }

/** Which group is on screen: the last one whose top has passed a line a third of the way down the viewport. */
function useActive(key: string): [string, (id: string) => void] {
  const [active, setActive] = useState(key.split(",")[0] ?? "");
  const lock = useRef(0);
  useEffect(() => {
    const ids = key.split(",");
    const onScroll = () => {
      if (Date.now() < lock.current) return;
      const line = window.innerHeight * 0.33;
      let cur = ids[0] ?? "";
      for (const id of ids) {
        const el = document.getElementById(id);
        if (el && el.getBoundingClientRect().top <= line) cur = id;
      }
      // At the very bottom the last short groups can never reach the line: pick the last one.
      if (window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 4) cur = ids[ids.length - 1] ?? cur;
      setActive(cur);
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);
    return () => { window.removeEventListener("scroll", onScroll); window.removeEventListener("resize", onScroll); };
  }, [key]);
  return [active, (id: string) => { lock.current = Date.now() + 700; setActive(id); }];
}

/** In-page navigation for Settings: a sticky rail on desktop, a sticky sideways-scrolling strip on phones. Both
 * follow the scroll (the current group is marked) and jump to a group on tap. Plain links, so they work without
 * script and keep the #hash in the address. */
export function SettingsNav({ groups }: { groups: SettingsGroup[] }) {
  const [active, pick] = useActive(groups.map((g) => g.id).join(","));
  const strip = useRef<HTMLUListElement>(null);

  useEffect(() => {  // keep the current chip in view on the phone strip
    const el = strip.current?.querySelector<HTMLElement>(`[data-id="${active}"]`);
    const box = strip.current;
    if (!el || !box || box.scrollWidth <= box.clientWidth) return;
    box.scrollTo({ left: el.offsetLeft - box.clientWidth / 2 + el.clientWidth / 2, behavior: prefersReducedMotion() ? "auto" : "smooth" });
  }, [active]);

  function go(e: React.MouseEvent<HTMLAnchorElement>, id: string) {
    const el = document.getElementById(id);
    if (!el) return;
    e.preventDefault();
    pick(id);
    el.scrollIntoView({ behavior: prefersReducedMotion() ? "auto" : "smooth", block: "start" });
    window.history.replaceState(null, "", `#${id}`);
    el.focus({ preventScroll: true });
  }

  return (
    <nav className="st-nav" aria-label="Settings sections">
      <ul ref={strip}>
        {groups.map((g) => (
          <li key={g.id} data-id={g.id}>
            <a href={`#${g.id}`} aria-current={active === g.id ? "location" : undefined} onClick={(e) => go(e, g.id)}>
              <Glyph k={g.glyph} size="sm" /><span>{g.label}</span>
            </a>
          </li>
        ))}
      </ul>
    </nav>
  );
}
