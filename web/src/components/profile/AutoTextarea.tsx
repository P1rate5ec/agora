"use client";
import { useLayoutEffect, useRef, type TextareaHTMLAttributes } from "react";

/** A textarea that grows with its text (up to `maxRows`), so a bio never hides behind a scrollbar on a phone. */
export function AutoTextarea({ maxRows = 14, value, ...rest }: TextareaHTMLAttributes<HTMLTextAreaElement> & { value: string; maxRows?: number }) {
  const ref = useRef<HTMLTextAreaElement>(null);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    const line = parseFloat(getComputedStyle(el).lineHeight) || 22;
    const max = line * maxRows + 24;
    el.style.height = `${Math.min(el.scrollHeight + 2, max)}px`;
    el.style.overflowY = el.scrollHeight > max ? "auto" : "hidden";
  }, [value, maxRows]);
  return <textarea ref={ref} rows={3} value={value} {...rest} className={`autosize${rest.className ? ` ${rest.className}` : ""}`} />;
}
