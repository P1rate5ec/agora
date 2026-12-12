"use client";
// The forum list's controls, as ONE row under the tabs (M40): a sort chip ("Hot ▾") that opens a sheet with the sorts
// and, for Top / Controversial, the time range in the same sheet (M41); the community chips (kit Chips, scrolling
// sideways with edge fades; the desktop rail replaces them); and a search icon that expands into a field.
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import {
  communityLabel, questions, QUESTION_SORTS, TOP_WINDOWS, type CommunityCard, type QuestionSort, type TopWindow,
} from "@/lib/api/questions";
import { useQuery } from "@/lib/useApi";
import { ActionItem, ActionList, BottomSheet, Chips, IconButton } from "@/components/kit";

const ALL_COMMUNITIES = "__all";

/** Search icon that expands into a field. Controlled: `open` lives in the page, so the phone top bar's search action
 * (useTopBarAction, D3) opens the same field. The in-row icon shows on wider screens only (`kit-narrow-hide`). */
export function SearchToggle({ initial, onSearch, open, onOpen }: {
  initial: string; onSearch: (q: string) => void; open: boolean; onOpen: (open: boolean) => void;
}) {
  const [v, setV] = useState(initial);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => { if (open && !initial) input.current?.focus(); }, [open, initial]);
  const submit = (e: FormEvent) => { e.preventDefault(); onSearch(v.trim()); };
  const close = () => { onOpen(false); setV(""); if (initial) onSearch(""); };
  if (!open) return <IconButton label="Search questions" icon="search" className="q-search-btn kit-narrow-hide" onClick={() => onOpen(true)} />;
  return (
    <form role="search" onSubmit={submit} className="q-search">
      <input ref={input} type="search" aria-label="Search questions" placeholder="Search questions" value={v} maxLength={200}
        enterKeyHint="search" onChange={(e) => setV(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Escape") close(); }} />
      <IconButton label="Close search" icon="×" onClick={close} />
    </form>
  );
}

/** "Hot ▾": one chip for the sort; the sheet holds the sorts and, for Top / Controversial, the time range. */
export function SortControl({ sort, t, onSort, onWindow }: {
  sort: QuestionSort; t: TopWindow; onSort: (s: QuestionSort) => void; onWindow: (t: TopWindow) => void;
}) {
  const [sheet, setSheet] = useState(false);
  const timed = sort === "top" || sort === "controversial";
  const sortLabel = QUESTION_SORTS.find((s) => s.id === sort)?.label ?? "Hot";
  const windowLabel = TOP_WINDOWS.find((w) => w.id === t)?.label ?? "All time";
  const label = timed ? `${sortLabel} · ${windowLabel}` : sortLabel;
  return (
    <>
      <button type="button" className="kit-chip q-sort-chip press" aria-haspopup="dialog" aria-label={`Sort: ${label}`}
        onClick={() => setSheet(true)}>
        <span className="q-sort-text">{label}</span><span aria-hidden="true" className="q-caret">▾</span>
      </button>
      <BottomSheet open={sheet} onClose={() => setSheet(false)} title="Sort questions" width={400}>
        <ActionList radio label="Sort">
          {QUESTION_SORTS.map((s) => (
            <ActionItem key={s.id} checked={sort === s.id}
              onClick={() => { onSort(s.id); if (s.id !== "top" && s.id !== "controversial") setSheet(false); }}>{s.label}</ActionItem>
          ))}
        </ActionList>
        {timed && (
          <>
            <p className="q-label q-sheet-label" id="q-window-l">Time range</p>
            <ActionList radio label="Time range">
              {TOP_WINDOWS.map((w) => (
                <ActionItem key={w.id} checked={t === w.id} onClick={() => { onWindow(w.id); setSheet(false); }}>{w.label}</ActionItem>
              ))}
            </ActionList>
          </>
        )}
      </BottomSheet>
    </>
  );
}

const live = (x: CommunityCard) => (x.status ?? "approved") === "approved";

/** Community chips (kit Chips): tap one to filter, tap it again to clear; the last chip opens the directory. */
export function CommunityChips({ active, onPick }: { active: string; onPick: (slug: string) => void }) {
  const router = useRouter();
  const c = useQuery(["questions", "communities"], () => questions.communities());
  if (!c.data) return <div className="q-chips-ph" aria-hidden="true" />;
  const seen = new Set<string>();
  const all = [...c.data.home.filter(live), ...c.data.popular].filter((x) => !seen.has(x.slug) && seen.add(x.slug));
  return (
    <Chips className="q-community-chips" label="Communities" value={active}
      items={[...all.map((x) => ({ id: x.slug, label: communityLabel(x.slug) })), { id: ALL_COMMUNITIES, label: "All communities ›" }]}
      onChange={(id) => (id === ALL_COMMUNITIES ? router.push("/questions/communities") : onPick(active === id ? "" : id))} />
  );
}
