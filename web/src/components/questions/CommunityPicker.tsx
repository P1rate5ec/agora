"use client";
// Choose where a question goes: a button that opens a searchable sheet of the communities the member can post in.
import { useState } from "react";
import { communityLabel, type CommunityCard } from "@/lib/api/questions";
import { BottomSheet } from "@/components/kit";

export function CommunityPicker({ value, options, onChange, loading }: {
  value: string; options: CommunityCard[]; onChange: (slug: string) => void; loading?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [find, setFind] = useState("");
  const current = options.find((c) => c.slug === value);
  const text = find.trim().toLowerCase();
  const list = options.filter((c) => !text || c.slug.includes(text) || c.name.toLowerCase().includes(text));
  const choose = (slug: string) => { onChange(slug); setOpen(false); setFind(""); };
  return (
    <>
      <button type="button" className="q-picker press" aria-haspopup="dialog" aria-labelledby="q-ask-community-l q-ask-community-v"
        onClick={() => setOpen(true)} disabled={loading}>
        <span id="q-ask-community-v" className="q-picker-value">
          {value ? <><strong>{communityLabel(value)}</strong>{current && <span className="muted"> · {current.name}</span>}</>
            : <span className="muted">No community (all members&apos; feed)</span>}
        </span>
        <span aria-hidden="true" className="q-picker-caret">▾</span>
      </button>
      <BottomSheet open={open} onClose={() => setOpen(false)} title="Post in" width={480}
        description="Only communities you joined or run. Questions without one go to all members' feed.">
        <input type="search" className="q-picker-find" aria-label="Find a community" placeholder="Find a community" value={find}
          onChange={(e) => setFind(e.target.value)} autoFocus />
        <div className="q-sheet-list" role="radiogroup" aria-label="Community">
          {!text && (
            <button type="button" role="radio" aria-checked={!value} className="q-sheet-item press" onClick={() => choose("")}>
              <span>No community <span className="small muted">all members&apos; feed</span></span>{!value && <span className="q-check" aria-hidden="true">✓</span>}
            </button>
          )}
          {list.map((c) => (
            <button key={c.slug} type="button" role="radio" aria-checked={value === c.slug} className="q-sheet-item press" onClick={() => choose(c.slug)}>
              <span><strong>{communityLabel(c.slug)}</strong> <span className="small muted">{c.name}</span></span>
              {value === c.slug && <span className="q-check" aria-hidden="true">✓</span>}
            </button>
          ))}
          {value && !current && <p className="small muted">{communityLabel(value)} is selected.</p>}
          {list.length === 0 && <p className="small muted q-sheet-empty">No community matches “{find}”. Join it first from the directory.</p>}
        </div>
      </BottomSheet>
    </>
  );
}
