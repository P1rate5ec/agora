"use client";
import { useCallback, useLayoutEffect, useState, type ReactNode } from "react";

export interface ChipItem { id: string; label: ReactNode; count?: number; disabled?: boolean }

/** Edge fade for a sideways-scrolling row: which ends have hidden content ("start", "end", "both" or none). Returns a
 * callback ref, the fade value for `data-fade`, and an onScroll handler. */
export function useEdgeFade<T extends HTMLElement>() {
  const [el, setEl] = useState<T | null>(null);
  const [fade, setFade] = useState<"" | "start" | "end" | "both">("");
  const update = useCallback(() => {
    if (!el) return;
    const start = el.scrollLeft > 2;
    const end = el.scrollLeft + el.clientWidth < el.scrollWidth - 2;
    setFade(start && end ? "both" : start ? "start" : end ? "end" : "");
  }, [el]);
  useLayoutEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- measure the scroller once it is laid out
    update();
    if (!el) return;
    // The row's own box rarely changes when its content does (a web font arriving, a count badge appearing): watch
    // the children too, and measure again once the fonts are in, so the fade shows whenever something is hidden.
    let live = true;
    void document.fonts?.ready?.then(() => { if (live) update(); });
    if (typeof ResizeObserver === "undefined") return () => { live = false; };
    const ro = new ResizeObserver(update);
    ro.observe(el);
    for (const child of el.children) ro.observe(child);
    return () => { live = false; ro.disconnect(); };
  }, [el, update]);
  return { ref: setEl, el, fade: fade || undefined, onScroll: update, update };
}

/** Filter chips (S2): one choice from a short list of filters, sentence case, in a row that scrolls sideways with
 * snap points, a fading edge where more chips hide, and the chosen chip kept in view. Buttons with aria-pressed in
 * a labelled group (filters are not tabs: they narrow the list below, they do not switch panels). */
export function Chips({ items, value, onChange, label, className, trailing }: {
  items: ChipItem[]; value: string; onChange: (id: string) => void; label: string; className?: string; trailing?: ReactNode;
}) {
  const { ref, el, fade, onScroll, update } = useEdgeFade<HTMLDivElement>();
  useLayoutEffect(() => {
    el?.querySelector<HTMLElement>('[aria-pressed="true"]')?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
    update();
  }, [value, el, update]);
  return (
    <div className={`kit-chips${className ? ` ${className}` : ""}`}>
      <div ref={ref} role="group" aria-label={label} className="kit-chips-row kit-hscroll" data-fade={fade} onScroll={onScroll}>
        {items.map((c) => (
          <button key={c.id} type="button" className="kit-chip press" aria-pressed={c.id === value} disabled={c.disabled}
            onClick={() => onChange(c.id)}>
            {c.label}{c.count !== undefined && <span className="kit-chip-count">{c.count}</span>}
          </button>
        ))}
      </div>
      {trailing}
    </div>
  );
}
