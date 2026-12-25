"use client";
import { useState, type FormEvent } from "react";
import type { Claim, Story, TimelineItem } from "@/lib/api/makingof";
import { formatDay } from "@/lib/format";

const evidence = (t: TimelineItem) => `${formatDay(t.at)}: ${t.who ? `${t.who}, ` : ""}${t.label}`;

/** Change the words. Every line keeps at least one piece of evidence, chosen from the record. */
export function StoryEditor({ story, busy, onSave, onCancel }: {
  story: Story; busy: boolean; onSave: (claims: Claim[], title: string) => void; onCancel: () => void;
}) {
  const [title, setTitle] = useState(story.title);
  const [lines, setLines] = useState(() => story.claims.map((c, i) => ({ ...c, key: i })));
  const [next, setNext] = useState(story.claims.length);
  const set = (key: number, patch: Partial<Claim>) => setLines((ls) => ls.map((l) => (l.key === key ? { ...l, ...patch } : l)));
  const bad = lines.some((l) => l.text.trim() && l.refs.length === 0);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    onSave(lines.filter((l) => l.text.trim()).map(({ text, refs }) => ({ text: text.trim(), refs })), title.trim());
  };
  return (
    <form className="card stack" onSubmit={submit} aria-label="Edit the story">
      <p className="small muted" style={{ margin: 0 }}>Saving asks everyone to approve again.</p>
      <div className="field">
        <label htmlFor="mo-title">Title</label>
        <input id="mo-title" type="text" maxLength={300} required value={title} onChange={(e) => setTitle(e.target.value)} />
      </div>
      <ol className="stack" style={{ margin: 0, paddingLeft: 18 }}>
        {lines.map((l, n) => (
          <li key={l.key}>
            <div className="stack">
              <div className="field">
                <label htmlFor={`mo-line-${l.key}`}>Line {n + 1}</label>
                <textarea id={`mo-line-${l.key}`} rows={3} maxLength={1000} value={l.text} onChange={(e) => set(l.key, { text: e.target.value })} />
              </div>
              <details open={l.refs.length === 0}>
                <summary>Evidence for line {n + 1} ({l.refs.length})</summary>
                <ul className="stack plain" style={{ marginTop: 8 }}>
                  {story.timeline.map((t) => (
                    <li key={t.ref}>
                      <label className="check">
                        <input type="checkbox" checked={l.refs.includes(t.ref)}
                          onChange={(e) => set(l.key, { refs: e.target.checked ? [...l.refs, t.ref] : l.refs.filter((r) => r !== t.ref) })} />
                        <span style={{ overflowWrap: "anywhere" }}>{evidence(t)}</span>
                      </label>
                    </li>
                  ))}
                </ul>
              </details>
              <div><button type="button" className="btn btn-sm btn-ghost" onClick={() => setLines((ls) => ls.filter((x) => x.key !== l.key))}>Remove line {n + 1}</button></div>
            </div>
          </li>
        ))}
      </ol>
      <div><button type="button" className="btn btn-sm" onClick={() => { setLines((ls) => [...ls, { key: next, text: "", refs: [] }]); setNext(next + 1); }}>Add a line</button></div>
      {bad && <p className="small" role="note">Choose evidence for every line before saving.</p>}
      <div className="row">
        <button type="submit" className="btn btn-primary" disabled={busy || bad || !title.trim() || !lines.some((l) => l.text.trim())}>{busy ? "Saving…" : "Save changes"}</button>
        <button type="button" className="btn" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
