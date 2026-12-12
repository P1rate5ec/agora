"use client";
import { forwardRef, useImperativeHandle, useRef, type FormEvent } from "react";
import { useDesktopAutoFocus } from "@/lib/autoFocus";
import { IconButton } from "@/components/kit";
import { Glyph } from "@/components/Glyph";

/** The search screen's own field: large, rounded, with a clear button. Typing searches by itself (the page debounces);
 * Enter searches at once and remembers the query for this visit only. */
export const SearchField = forwardRef<HTMLInputElement, {
  value: string; onChange: (v: string) => void; onSubmit: () => void; onClear: () => void; autoFocus?: boolean;
}>(function SearchField({ value, onChange, onSubmit, onClear, autoFocus }, ref) {
  const own = useRef<HTMLInputElement>(null);
  useImperativeHandle(ref, () => own.current!, []);
  // `autoFocus` focuses on desktops only: on a phone it would open the keyboard on arrival (D2).
  useDesktopAutoFocus(own, !!autoFocus);
  function submit(e: FormEvent) {
    e.preventDefault();
    onSubmit();
  }
  return (
    <form role="search" aria-label="Search Agora" className="sr-field" onSubmit={submit}>
      <Glyph k="search" />
      <label htmlFor="search-page-q" className="sr-only">Search Agora</label>
      <input ref={own} id="search-page-q" type="search" name="q" value={value}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Escape" && value) { e.preventDefault(); onClear(); } }}
        placeholder="Search Agora" autoComplete="off" enterKeyHint="search" maxLength={200} />
      {value && <IconButton className="sr-clear" label="Clear search" icon={<span>×</span>} onClick={onClear} />}
    </form>
  );
});
