"use client";
import { useCallback, useId, useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { useEdgeFade } from "./Chips";

/** `count` shows a badge: `countTone` "accent" (default, pink: unread / needs you) or "neutral" (a plain total). */
export interface TabItem { id: string; label: ReactNode; count?: number; countTone?: "accent" | "neutral"; disabled?: boolean }

const tabId = (base: string, id: string) => `${base}-tab-${id}`;
const panelId = (base: string, id: string) => `${base}-panel-${id}`;

/** Tab bar (WAI-ARIA tabs, automatic activation): arrow keys move and select, Home/End jump, only the selected tab is
 * in the Tab order. Scrolls sideways when it does not fit (snap, 16px inset, a fading edge where tabs hide) and keeps
 * the selected tab in view; the underline slides to the selected tab. Rules (S2): a screen's primary tabs pass
 * `sticky` and are the FIRST element under the top bar (page actions go to the top bar or an overflow menu; filters
 * below the tabs are <Chips>, not tabs). Labels: short, one or two words, sentence case. Pair with
 * <TabPanel base={...} id={...}>. */
export function Tabs({ items, value, onChange, label, sticky = false, base: baseProp, className }: {
  items: TabItem[]; value: string; onChange: (id: string) => void; label: string; sticky?: boolean; base?: string; className?: string;
}) {
  const auto = useId();
  const base = baseProp ?? auto;
  const list = useRef<HTMLDivElement>(null);
  const { ref: edgeRef, fade, onScroll } = useEdgeFade<HTMLDivElement>();
  const setList = useCallback((el: HTMLDivElement | null) => { list.current = el; edgeRef(el); }, [edgeRef]);
  const [bar, setBar] = useState<{ left: number; width: number } | null>(null);

  const measure = useCallback(() => {
    const el = list.current?.querySelector<HTMLElement>('[aria-selected="true"]');
    if (!el) return;
    setBar({ left: el.offsetLeft, width: el.offsetWidth });
    // Keep the chosen tab in view, clear of the faded edge (M23/M24).
    const box = list.current;
    if (box && box.scrollWidth > box.clientWidth) {
      const pad = 40;  // clear of the 32px fade
      if (el.offsetLeft - pad < box.scrollLeft) box.scrollLeft = Math.max(0, el.offsetLeft - pad);
      else if (el.offsetLeft + el.offsetWidth + pad > box.scrollLeft + box.clientWidth) box.scrollLeft = el.offsetLeft + el.offsetWidth + pad - box.clientWidth;
    }
  }, []);
  useLayoutEffect(() => { measure(); }, [measure, value, items.length]);
  useLayoutEffect(() => {
    if (typeof ResizeObserver === "undefined" || !list.current) return;
    const ro = new ResizeObserver(() => measure());
    ro.observe(list.current);
    // A count badge that arrives later widens its tab and moves the ones after it: the underline follows.
    for (const tab of list.current.querySelectorAll('[role="tab"]')) ro.observe(tab);
    return () => ro.disconnect();
  }, [measure, items.length]);

  const enabled = items.filter((t) => !t.disabled);
  const onKey = (e: KeyboardEvent) => {
    const i = enabled.findIndex((t) => t.id === value);
    let next: TabItem | undefined;
    if (e.key === "ArrowRight") next = enabled[(i + 1) % enabled.length];
    else if (e.key === "ArrowLeft") next = enabled[(i - 1 + enabled.length) % enabled.length];
    else if (e.key === "Home") next = enabled[0];
    else if (e.key === "End") next = enabled[enabled.length - 1];
    if (!next) return;
    e.preventDefault();
    onChange(next.id);
    document.getElementById(tabId(base, next.id))?.focus();
  };

  return (
    <div className={`kit-tabs${sticky ? " kit-tabs-sticky" : ""}${className ? ` ${className}` : ""}`} data-primary={sticky || undefined}>
      <div ref={setList} role="tablist" aria-label={label} className="kit-tablist kit-hscroll" onKeyDown={onKey}
        data-fade={fade} onScroll={onScroll}>
        {items.map((t) => {
          const on = t.id === value;
          return (
            <button key={t.id} id={tabId(base, t.id)} type="button" role="tab" aria-selected={on} aria-controls={panelId(base, t.id)}
              tabIndex={on ? 0 : -1} disabled={t.disabled} className="kit-tab" onClick={() => onChange(t.id)}>
              <span>{t.label}</span>
              {t.count !== undefined && t.count > 0 && <span className={`kit-tab-count${t.countTone === "neutral" ? " is-neutral" : ""}`}>{t.count}</span>}
            </button>
          );
        })}
        {bar && <span className="kit-tab-bar" aria-hidden="true" style={{ transform: `translateX(${bar.left}px)`, width: bar.width }} />}
      </div>
    </div>
  );
}

/** The panel for one tab. Render only the selected one (or all, with `hidden` on the others). */
export function TabPanel({ base, id, children, className }: { base: string; id: string; children: ReactNode; className?: string }) {
  return (
    <div role="tabpanel" id={panelId(base, id)} aria-labelledby={tabId(base, id)} tabIndex={0} className={`kit-tabpanel${className ? ` ${className}` : ""}`}>
      {children}
    </div>
  );
}
