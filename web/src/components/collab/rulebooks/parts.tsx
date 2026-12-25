"use client";
import { describe, percent, TEMPLATES } from "./words";
import type { Owners, Version } from "./api";

export const message = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong");

export function Settings({ v }: { v: Version }) {
  return (
    <>
      <p className="small muted" style={{ margin: 0 }}>{TEMPLATES[v.template].explain}</p>
      <dl className="stack" style={{ margin: 0 }}>
        {describe(v.template, v.params).map(([k, text]) => (
          <div key={k}><dt className="small muted">{k}</dt><dd style={{ margin: 0 }}>{text}</dd></div>
        ))}
      </dl>
    </>
  );
}

export function Shares({ o, label }: { o: Owners; label: string }) {
  return (
    <div className="stack">
      <ul aria-label={label} style={{ listStyle: "none", padding: 0, margin: 0 }}>
        {o.owners.map((s) => (
          <li key={s.user_id ?? s.name} className="spread"><span>{s.name}</span><strong>{percent(s.share_bps)}</strong></li>
        ))}
      </ul>
      {o.contributors.length > 0 && <p className="small">Named as contributors: {o.contributors.map((c) => c.name).join(", ")}</p>}
      {o.notes.map((n) => <p key={n} className="small muted">Note: {n}.</p>)}
    </div>
  );
}
