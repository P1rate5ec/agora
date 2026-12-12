"use client";
import { forwardRef, type FormEvent } from "react";
import { IconButton } from "@/components/kit";
import { Glyph } from "@/components/Glyph";

/** The search screen's own field: large, rounded, with a clear button. Typing searches by itself (the page debounces);
 * Enter searches at once and remembers the query for this visit only. */
export const SearchField = forwardRef<HTMLInputElement, {
  value: string; onChange: (v: string) => void; onSubmit: () => void; onClear: () => void; autoFocus?: boolean;
}>(function SearchField({ value, onChange, onSubmit, onClear, autoFocus }, ref) {
  function submit(e: FormEvent) {
    e.preventDefault();
    onSubmit();
  }
  return (
    <form role="search" aria-label="Search Agora" className="sr-field" onSubmit={submit}>
      <Glyph k="search" />
      <label htmlFor="search-page-q" className="sr-only">Search Agora</label>
      <input ref={ref} id="search-page-q" type="search" name="q" value={value} autoFocus={autoFocus}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Escape" && value) { e.preventDefault(); onClear(); } }}
        placeholder="People, groups, posts, papers, your chats" autoComplete="off" enterKeyHint="search" maxLength={200} />
      {value && <IconButton className="sr-clear" label="Clear search" icon={<span>×</span>} onClick={onClear} />}
    </form>
  );
});
