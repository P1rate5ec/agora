"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { coldread, type SubmissionRow, type Target } from "@/lib/api/coldread";
import { useApi } from "@/lib/useApi";
import { useAction } from "@/lib/useAction";
import { CardTitle, SectionHeading } from "@/components/kit";
import { Async, timeAgo } from "@/components/ui";

const MIN = 200;
const MAX = 4000;

/** My abstracts and handing in a new one. */
export function MineTab() {
  const state = useApi(() => coldread.mine(), []);
  const more = useAction();
  return (
    <div className="stack">
      <Async state={state} skeleton="row">
        {(d) => (
          <div className="stack">
            {d.items.map((s) => <Row key={s.id} s={s} />)}
            {more.error && <p role="alert" className="alert alert-error small">{more.error}</p>}
            {d.more && <button type="button" className="btn" disabled={more.busy} onClick={async () => {
              const next = await more.run(() => coldread.mine(d.items.length));
              if (next) state.setData((c) => ({ items: [...(c?.items ?? []), ...next.items], more: next.more }));
            }}>{more.busy ? "Loading…" : "Show older"}</button>}
          </div>
        )}
      </Async>
      <SubmitForm />
    </div>
  );
}

function Row({ s }: { s: SubmissionRow }) {
  return (
    <article className="card">
      <CardTitle as="h2"><Link href={`/cold-read?abstract=${encodeURIComponent(s.id)}`}>{s.title || "Untitled"}</Link></CardTitle>
      <p className="small muted">{s.readings === 0 ? "No readings yet" : s.readings === 1 ? "1 reading" : `${s.readings} readings`}{s.status === "open" ? " · looking for readers" : " · closed"} · {timeAgo(s.created_at)}</p>
    </article>
  );
}

const TARGETS: { value: Target; label: string }[] = [
  { value: "outside_field", label: "Someone outside my field" }, { value: "anyone", label: "Anyone" }, { value: "field", label: "Someone from one field" },
];

function SubmitForm() {
  const router = useRouter();
  const act = useAction();
  const me = useApi(() => coldread.me(), []);
  const [title, setTitle] = useState("");
  const [abstract, setAbstract] = useState("");
  const [target, setTarget] = useState<Target>("outside_field");
  const [field, setField] = useState("");
  const n = abstract.trim().length;
  async function submit(e: FormEvent) {
    e.preventDefault();
    const s = await act.run(() => coldread.submit({ title: title.trim(), abstract: abstract.trim(), target, target_field: target === "field" ? field.trim() : "" }));
    if (s) router.push(`/cold-read?abstract=${encodeURIComponent(s.id)}`);
  }
  return (
    <form className="card stack" onSubmit={submit} aria-label="Get a cold read">
      <SectionHeading glyph="new">Get a cold read</SectionHeading>
      <p className="small muted">People you know, work with or have written with are never asked. Readers do not learn who you are, but they do read your text, so take out names if that matters.</p>
      <div className="field">
        <label htmlFor="cr-title">Title</label>
        <input id="cr-title" required maxLength={300} value={title} onChange={(e) => setTitle(e.target.value)} />
      </div>
      <div className="field">
        <label htmlFor="cr-abstract">Abstract</label>
        <textarea id="cr-abstract" rows={8} required minLength={MIN} maxLength={MAX} value={abstract} onChange={(e) => setAbstract(e.target.value)} aria-describedby="cr-abstract-h" />
        <p id="cr-abstract-h" className="hint">{n < MIN ? `${MIN - n} more characters needed` : `${n} of ${MAX} characters`}</p>
      </div>
      <fieldset className="fd-choice">
        <legend className="lbl lbl-ink">Who should read it?</legend>
        {TARGETS.map((t) => <label key={t.value}><input type="radio" name="cr-target" checked={target === t.value} onChange={() => setTarget(t.value)} /> <span>{t.label}</span></label>)}
      </fieldset>
      {target === "field" && (
        <div className="field">
          <label htmlFor="cr-field">Which field?</label>
          <input id="cr-field" required maxLength={200} value={field} onChange={(e) => setField(e.target.value)} placeholder="Ecology" />
        </div>
      )}
      {me.data && <p className="small muted">Some people open it and never answer, so up to {me.data.readers_next + 2} people may see your text. You can always see how many did.</p>}
      {act.error && <p role="alert" className="alert alert-error small">{act.error}</p>}
      <div className="row">
        <button type="submit" className="btn btn-primary" disabled={act.busy || n < MIN}>{act.busy ? "Sending…" : me.data ? `Ask ${me.data.readers_next} readers` : "Ask for readers"}</button>
      </div>
    </form>
  );
}
