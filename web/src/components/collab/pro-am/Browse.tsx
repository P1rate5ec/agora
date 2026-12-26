"use client";
import { useState, type FormEvent } from "react";
import { BlockReport } from "@/components/BlockReport";
import { Async, EmptyState } from "@/components/ui";
import { Select } from "@/components/kit/Select";
import { EQUIPMENT, KINDS, PAGE, proam, type Filters, type ProamRequestView } from "@/lib/api/proam";
import { useApi } from "@/lib/useApi";
import { Field, Problem, RequestFacts, RequestMeta, useAction } from "./common";
import { ReportContent } from "@/components/ReportContent";

const any = (label: string, m: Record<string, string>) => [{ value: "", label }, ...Object.entries(m).map(([value, l]) => ({ value, label: l }))];

function OpenRequest({ r, hasProfile, toProfile }: {
  r: ProamRequestView; hasProfile: boolean; toProfile: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const [sent, setSent] = useState(false);
  const act = useAction();
  return (
    <article className="card stack" aria-label={r.title}>
      <div className="spread">
        <h2 style={{ margin: 0 }}>{r.title}</h2>
        {(r.match_score ?? 0) > 0 && <span className="tag tag-accent">Fits your equipment</span>}
      </div>
      <RequestMeta r={r} />
      <p className="small muted" style={{ margin: 0 }}>Asked by {r.requester_name} · {r.spots_left} of {r.max_takers} places free</p>
      <div className="row">
        <button type="button" className="btn btn-sm" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Hide details" : "Details"}</button>
      </div>
      {open && (
        <div className="stack">
          <RequestFacts r={r} />
          {sent ? <p role="status">Offer sent. {r.requester_name} chooses who does it; follow it under My work.</p>
            : !hasProfile ? (
              <p className="notice">Add your equipment and region before you offer. <button type="button" className="btn btn-sm" onClick={toProfile}>Set up my profile</button></p>
            ) : r.spots_left === 0 ? <p className="notice">Every place is taken.</p> : (
              <form className="stack" aria-label={`Offer to help with ${r.title}`} onSubmit={async (ev: FormEvent) => {
                ev.preventDefault();
                if (await act.run(() => proam.claim(r.id, note.trim()))) setSent(true);
              }}>
                <Field id={`note-${r.id}`} label="Note to the researcher (optional)" hint="Say what you would use. Do not give your address.">
                  <textarea id={`note-${r.id}`} maxLength={500} value={note} onChange={(ev) => setNote(ev.target.value)} />
                </Field>
                <div className="row"><button type="submit" className="btn btn-primary" disabled={act.busy}>{act.busy ? "Sending…" : "Offer to help"}</button></div>
              </form>
            )}
          <Problem error={act.error} />
          <ReportContent surface="proam:request" id={r.id} what="this request" />
          <BlockReport targetType="user" targetId={r.requester_id} userId={r.requester_id} name={r.requester_name} />
        </div>
      )}
    </article>
  );
}

/** Open requests, best fit for your equipment and region first. */
export function Browse({ hasProfile, toProfile }: { hasProfile: boolean; toProfile: () => void }) {
  const [draft, setDraft] = useState<Filters>({});
  const [filters, setFilters] = useState<Filters>({});
  const [pages, setPages] = useState(1);
  const list = useApi(async () => {
    const got = await Promise.all(Array.from({ length: pages }, (_, i) => proam.open(filters, i * PAGE)));
    return got.flat();
  }, [filters, pages]);
  return (
    <div className="stack">
      <form className="stack" role="search" aria-label="Filter requests" onSubmit={(ev) => { ev.preventDefault(); setPages(1); setFilters({ ...draft }); }}>
        <Field id="f-q" label="Words"><input id="f-q" value={draft.q ?? ""} maxLength={100} onChange={(ev) => setDraft({ ...draft, q: ev.target.value })} /></Field>
        <div className="tool-filters">
        <Field id="f-region" label="Region"><input id="f-region" value={draft.region ?? ""} maxLength={40} placeholder="For example CA-ON" onChange={(ev) => setDraft({ ...draft, region: ev.target.value })} /></Field>
        <Field id="f-eq" label="Equipment"><Select id="f-eq" value={draft.equipment ?? ""} onChange={(v) => setDraft({ ...draft, equipment: v })} options={any("Any equipment", EQUIPMENT)} /></Field>
        <Field id="f-kind" label="Kind of work"><Select id="f-kind" value={draft.kind ?? ""} onChange={(v) => setDraft({ ...draft, kind: v })} options={any("Any kind", KINDS)} /></Field>
        </div>
        <div><button type="submit" className="btn">Show</button></div>
      </form>
      <Async state={list} empty={(d) => d.length === 0} emptyState={<EmptyState title="No open requests match" text="Try fewer filters, or check back later." />}>
        {(rows) => (
          <div className="stack">
            {rows.map((r) => <OpenRequest key={r.id} r={r} hasProfile={hasProfile} toProfile={toProfile} />)}
            {rows.length >= pages * PAGE && <button type="button" className="btn" onClick={() => setPages(pages + 1)}>Load more</button>}
          </div>
        )}
      </Async>
    </div>
  );
}
