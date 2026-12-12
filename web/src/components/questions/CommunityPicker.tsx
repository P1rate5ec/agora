"use client";
// Choose where a question goes: a button that opens a searchable sheet of the communities the member can post in.
import { useState } from "react";
import { communityLabel, type CommunityCard } from "@/lib/api/questions";
import { ActionItem, ActionList, ActionNote, BottomSheet } from "@/components/kit";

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
        <ActionList radio label="Community">
          {!text && (
            <ActionItem checked={!value} onClick={() => choose("")}>No community <span className="small muted">all members&apos; feed</span></ActionItem>
          )}
          {list.map((c) => (
            <ActionItem key={c.slug} checked={value === c.slug} onClick={() => choose(c.slug)}>
              <strong>{communityLabel(c.slug)}</strong> <span className="small muted">{c.name}</span>
            </ActionItem>
          ))}
          {value && !current && <ActionNote>{communityLabel(value)} is selected.</ActionNote>}
          {list.length === 0 && <ActionNote>No community matches “{find}”. Join it first from the directory.</ActionNote>}
        </ActionList>
      </BottomSheet>
    </>
  );
}
