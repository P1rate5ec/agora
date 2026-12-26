"use client";
import { useState, type FormEvent } from "react";
import { BottomSheet, EmptyState, SegmentedControl, toast } from "@/components/kit";
import { ReportContent } from "@/components/ReportContent";
import { PreviewTag } from "@/components/FeatureScreen";
import { Async, PageHeader, Tags } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { ListInput } from "@/components/ListInput";
import { Person, useAction } from "@/components/deals/parts";
import { deadends, type DeadEnd, type DeadEndVisibility } from "@/lib/api/deadends";
import { getSession } from "@/lib/auth/session";
import { When } from "@/lib/format/When";
import { useApi } from "@/lib/useApi";
import "@/styles/governance.css";

/** What did not work: a board to search before trying something, and a place to write down your own. */
export function DeadEnds() {
  const [typed, setTyped] = useState("");
  const [q, setQ] = useState("");
  const [form, setForm] = useState<DeadEnd | "new" | null>(null);
  const state = useApi(() => deadends.search(q), [q]);
  const search = (e: FormEvent) => { e.preventDefault(); setQ(typed.trim()); };
  const clear = () => { setTyped(""); setQ(""); };
  return (
    <>
    <PageHeader title="Dead ends" subtitle="Things that did not work, so nobody has to find out twice."
      actions={<><PreviewTag /><button type="button" className="btn btn-primary" onClick={() => setForm("new")}>Write one down</button></>} />
    <div className="stack">
      <form role="search" className="deal-search" onSubmit={search}>
        <label htmlFor="de-q" className="sr-only">Search dead ends</label>
        <input id="de-q" type="search" value={typed} onChange={(e) => { setTyped(e.target.value); if (!e.target.value) setQ(""); }} placeholder="What will you try?" />
        <button type="submit" className="btn">Search</button>
      </form>
      <Async state={state} skeleton="card" empty={(l) => !l.length}
        emptyState={q ? <EmptyState glyph="search" title="Nobody has written that down" text="It may still have failed somewhere. If you try it and it does not work, add it here." actions={[{ label: "Show all", onClick: clear }]} />
          : <EmptyState glyph="stop" title="No dead ends yet" text="What did you try that did not work? Two lines can save someone a month." actions={[{ label: "Write the first one", onClick: () => setForm("new") }]} />}>
        {(list) => <ul className="gov-list" aria-label="Dead ends">{list.map((d) => <Row key={d.id} d={d} onEdit={() => setForm(d)} onGone={state.reload} />)}</ul>}
      </Async>
      <BottomSheet open={!!form} onClose={() => setForm(null)} title={form && form !== "new" ? "Edit" : "What did not work?"}>
        {form && <EntryForm key={form === "new" ? "new" : form.id} d={form === "new" ? null : form} onDone={() => { setForm(null); state.reload(); }} />}
      </BottomSheet>
    </div>
    </>
  );
}

function Row({ d, onEdit, onGone }: { d: DeadEnd; onEdit: () => void; onGone: () => void }) {
  const own = d.author_id === getSession()?.userId;
  const a = useAction();
  return (
    <li className="card stack">
      <div className="gov-head"><h2>{d.title}</h2>{own && <span className="tag">{d.visibility === "public" ? "Everyone can see it" : "Your connections can see it"}</span>}</div>
      {d.body && <p className="gov-text">{d.body}</p>}
      <Tags items={d.methods} label="Methods" />
      <div className="spread">
        <span className="row small"><Person id={d.author_id} /><span className="muted"><When at={d.created_at} /></span></span>
        {own && <span className="row"><button type="button" className="btn btn-sm" onClick={onEdit}>Edit</button>
          <ConfirmButton label="Delete" question="Delete this for good?" yesLabel="Delete" onConfirm={async () => { if (await a.run(() => deadends.remove(d.id))) onGone(); }} /></span>}
        <ReportContent surface="feed:dead_end" id={d.id} what="this entry" mine={own} />
      </div>
      {a.error && <p role="alert" className="alert alert-error">{a.error}</p>}
    </li>
  );
}

function EntryForm({ d, onDone }: { d: DeadEnd | null; onDone: () => void }) {
  const [title, setTitle] = useState(d?.title ?? "");
  const [body, setBody] = useState(d?.body ?? "");
  const [methods, setMethods] = useState(d?.methods ?? []);
  const [visibility, setVisibility] = useState<DeadEndVisibility>(d?.visibility ?? "private");
  const a = useAction();
  async function submit(e: FormEvent) {
    e.preventDefault();
    const entry = { title: title.trim(), body: body.trim(), methods, visibility };
    if (await a.run(() => (d ? deadends.update(d.id, entry) : deadends.create(entry)))) { toast("Saved"); onDone(); }
  }
  return (
    <form className="stack" aria-label="Record a dead end" onSubmit={(e) => void submit(e)}>
      <div className="field"><label htmlFor="de-title">In one line</label>
        <input id="de-title" required maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Dye tracing in clay soil" /></div>
      <div className="field"><label htmlFor="de-body">What happened (optional)</label>
        <textarea id="de-body" rows={4} maxLength={5000} value={body} onChange={(e) => setBody(e.target.value)} placeholder="What you tried, what you saw, and why you stopped" /></div>
      <ListInput id="de-methods" label="Methods (optional)" value={methods} onChange={setMethods} />
      <div className="field"><span className="small" aria-hidden="true">Who can see it?</span>
        <SegmentedControl label="Who can see it?" value={visibility} onChange={(v) => setVisibility(v as DeadEndVisibility)}
          options={[{ value: "private", label: "My connections" }, { value: "public", label: "Everyone" }]} />
        <span className="hint">Your name is on it either way.</span></div>
      {a.error && <p role="alert" className="alert alert-error">{a.error}</p>}
      <div><button type="submit" className="btn btn-primary" disabled={a.busy || !title.trim()}>{a.busy ? "Saving…" : "Save"}</button></div>
    </form>
  );
}
