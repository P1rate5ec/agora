"use client";
// The forum list's controls: a search that collapses to an icon, one compact sort row (chips that scroll sideways,
// plus a time-window chip that opens a sheet) and the sideways-scrolling community chips.
import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  communityLabel, questions, QUESTION_SORTS, TOP_WINDOWS, type CommunityCard, type QuestionSort, type TopWindow,
} from "@/lib/api/questions";
import { useQuery } from "@/lib/useApi";
import { BottomSheet, IconButton } from "@/components/kit";

const SearchIcon = (
  <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
    <circle cx="8.5" cy="8.5" r="5.5" /><path d="M13 13 L17.5 17.5" />
  </svg>
);

/** Search icon that expands into a field. Open from the start when a search is active. */
export function SearchToggle({ initial, onSearch }: { initial: string; onSearch: (q: string) => void }) {
  const [open, setOpen] = useState(!!initial);
  const [v, setV] = useState(initial);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => { if (open && !initial) input.current?.focus(); }, [open, initial]);
  const submit = (e: FormEvent) => { e.preventDefault(); onSearch(v.trim()); };
  if (!open) return <IconButton label="Search questions" icon={SearchIcon} className="q-search-btn" onClick={() => setOpen(true)} />;
  return (
    <form role="search" onSubmit={submit} className="q-search">
      <span className="q-search-icon" aria-hidden="true">{SearchIcon}</span>
      <input ref={input} type="search" aria-label="Search questions" placeholder="Search questions" value={v} maxLength={200}
        enterKeyHint="search" onChange={(e) => setV(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Escape") { setOpen(false); if (initial) onSearch(""); } }} />
      <IconButton label="Close search" icon={<span aria-hidden="true">×</span>} onClick={() => { setOpen(false); setV(""); if (initial) onSearch(""); }} />
    </form>
  );
}

/** Hot / New / Top / Controversial / Unanswered as one scrolling chip row; Top and Controversial add a time chip. */
export function SortControl({ sort, t, onSort, onWindow }: {
  sort: QuestionSort; t: TopWindow; onSort: (s: QuestionSort) => void; onWindow: (t: TopWindow) => void;
}) {
  const [sheet, setSheet] = useState(false);
  const timed = sort === "top" || sort === "controversial";
  const label = TOP_WINDOWS.find((w) => w.id === t)?.label ?? "All time";
  return (
    <div className="q-sortbar" role="group" aria-label="Sort">
      <div className="q-chiprow q-fade" data-scroll-x="">
        {QUESTION_SORTS.map((s) => (
          <button key={s.id} type="button" className={`q-chip press${sort === s.id ? " is-on" : ""}`} aria-pressed={sort === s.id}
            onClick={() => onSort(s.id)}>{s.label}</button>
        ))}
      </div>
      {timed && (
        <button type="button" className="q-chip q-chip-window press" aria-haspopup="dialog" aria-label={`Time window: ${label}`}
          onClick={() => setSheet(true)}>{label} <span aria-hidden="true">▾</span></button>
      )}
      <BottomSheet open={sheet} onClose={() => setSheet(false)} title="Time window" width={380}>
        <div className="q-sheet-list" role="radiogroup" aria-label="Time window">
          {TOP_WINDOWS.map((w) => (
            <button key={w.id} type="button" role="radio" aria-checked={t === w.id} className="q-sheet-item press"
              onClick={() => { onWindow(w.id); setSheet(false); }}>
              <span>{w.label}</span>{t === w.id && <span aria-hidden="true" className="q-check">✓</span>}
            </button>
          ))}
        </div>
      </BottomSheet>
    </div>
  );
}

const live = (x: CommunityCard) => (x.status ?? "approved") === "approved";

/** Community chips: one row that scrolls sideways with snap and soft edges, never a wall of wrapped tags. */
export function CommunityChips({ active, onPick }: { active: string; onPick: (slug: string) => void }) {
  const c = useQuery(["questions", "communities"], () => questions.communities());
  if (!c.data) return <div className="q-chiprow q-chips-ph" aria-hidden="true" />;
  const seen = new Set<string>();
  const all = [...c.data.home.filter(live), ...c.data.popular].filter((x) => !seen.has(x.slug) && seen.add(x.slug));
  return (
    <nav className="q-chiprow q-fade q-community-chips" aria-label="Communities" data-scroll-x="">
      {all.map((x) => (
        <button key={x.slug} type="button" className={`q-chip q-chip-c press${active === x.slug ? " is-on" : ""}`} aria-pressed={active === x.slug}
          onClick={() => onPick(active === x.slug ? "" : x.slug)}>{communityLabel(x.slug)}</button>
      ))}
      <Link className="q-chip q-chip-more press" href="/questions/communities">All communities</Link>
    </nav>
  );
}
