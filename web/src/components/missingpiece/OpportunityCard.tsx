"use client";
import Link from "next/link";
import { useState } from "react";
import { ConfirmButton } from "@/components/Confirm";
import { BottomSheet, CardTitle, ErrorState, Skeleton } from "@/components/kit";
import { StatusTag, Tags } from "@/components/ui";
import { When } from "@/lib/format/When";
import { opportunities, type OppKind, type Opportunity } from "@/lib/api/missingpiece";
import { useApi } from "@/lib/useApi";
import { AskPeople } from "./TeamAsks";
import { errText, OutLink, PersonLink, PlainText, useAct } from "./common";
import { ReportContent } from "@/components/ReportContent";

export const OPP_KIND_LABELS: Record<OppKind, string> = { grant: "Grant", conference: "Conference", postdoc: "Postdoc", job: "Job" };
const MAX_TEAM = 8;

export function OpportunityCard({ o, onChange, onTeam }: { o: Opportunity; onChange: () => void; onTeam: () => void }) {
  const [teaming, setTeaming] = useState(false);
  const [, act] = useAct();
  const open = o.open ?? o.status === "open";
  return (
    <article className="card mp-card">
      <div className="mp-card-head">
        <CardTitle as="h2">{o.title}</CardTitle>
        {open ? <span className="tag">{OPP_KIND_LABELS[o.kind] ?? "Other"}</span> : <StatusTag status="closed" label={o.status === "open" ? "Deadline passed" : "Closed"} />}
      </div>
      <p className="mp-meta">
        {o.deadline ? <>Deadline <When at={o.deadline} day /></> : "No deadline"} · shared by {o.mine ? "you" : <PersonLink id={o.poster_id} name={o.poster_name} />}
      </p>
      <PlainText text={o.description} />
      <div><ReportContent surface="missingpiece:opportunity" id={o.id} what="this opportunity" /></div>
      <Tags items={o.fields} label="Fields" />
      <div className="mp-acts">
        {open && <button type="button" className="btn btn-primary btn-sm" onClick={() => setTeaming(true)}>Find a team</button>}
        {o.url && <OutLink url={o.url} label="Read the call" />}
        {o.mine && open && <ConfirmButton label="Close" danger={false} yesLabel="Close it" question="Take this off the list?"
          onConfirm={async () => { if (await act(() => opportunities.close(o.id), "Closed.")) onChange(); }} />}
      </div>
      {teaming && <TeamSheet o={o} onClose={() => setTeaming(false)} onDone={() => { setTeaming(false); onTeam(); }} />}
    </article>
  );
}

/** Pick people whose public profile fits, or who said yes to a private ask; each one joins only when they accept. */
export function TeamSheet({ o, onClose, onDone }: { o: Pick<Opportunity, "id" | "title">; onClose: () => void; onDone: () => void }) {
  const people = useApi(() => opportunities.matches(o.id), [o.id]);
  const asks = useApi(() => opportunities.asks(o.id), [o.id]);
  const [another, setAnother] = useState(false);
  const [picked, setPicked] = useState<string[]>([]);
  const [name, setName] = useState("");
  const [busy, act] = useAct();
  const toggle = (u: string) => setPicked(picked.includes(u) ? picked.filter((x) => x !== u) : [...picked, u]);
  const team = another ? null : asks.data?.team ?? null;
  const yes = (asks.data?.interested ?? []).filter((p) => !p.invited);
  const known = new Set((asks.data?.interested ?? []).map((p) => p.user_id));
  const rows = [...yes.map((p) => ({ ...p, why: "Said they are interested" })), ...(people.data ?? []).filter((m) => !known.has(m.user_id))];
  return (
    <BottomSheet open onClose={onClose} title="Find a team" width={560}
      description={`${team ? "People you pick are invited to your team." : "Pick people and we make a group for you."} They join only if they say yes.`}
      footer={<div className="mp-acts"><button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button>
        <button type="submit" form="mp-team" className="btn btn-primary" disabled={busy || !picked.length}>{busy ? "Inviting…" : picked.length ? `Invite ${picked.length}` : "Invite"}</button></div>}>
      <form id="mp-team" className="mp-form" onSubmit={async (e) => {
        e.preventDefault();
        if (await act(() => opportunities.team(o.id, picked, team ? "" : name.trim(), team?.group_id ?? null), team ? "Invited to your team." : "Your team group is ready. We asked them to join.")) onDone();
      }}>
        {people.error ? <ErrorState compact message={errText(new Error(people.error))} onRetry={people.reload} />
          : !people.data ? <Skeleton variant="row" count={3} label="Finding people" />
            : !rows.length ? <p className="muted">Nobody shows a fitting profile in public. You can still ask in private, below.</p>
              : <>
                <fieldset className="field"><legend>Who fits (up to {MAX_TEAM})</legend>
                  {rows.map((m) => (
                    <label key={m.user_id} className="mp-choice">
                      <input type="checkbox" checked={picked.includes(m.user_id)} disabled={!picked.includes(m.user_id) && picked.length >= MAX_TEAM} onChange={() => toggle(m.user_id)} />
                      <span><strong>{m.display_name}</strong>{m.why && <span className="small muted">{m.why}</span>}
                        <Link className="small" href={`/profile/${encodeURIComponent(m.user_id)}`}>View profile<span className="sr-only"> of {m.display_name}</span></Link></span>
                    </label>))}
                </fieldset>
                {asks.data?.team && <label className="check"><input type="checkbox" checked={another} onChange={(e) => setAnother(e.target.checked)} /> <span>Start another group instead of using “{asks.data.team.name}”</span></label>}
                {!team && <div className="field"><label htmlFor="mp-team-n">Group name (optional)</label>
                  <input id="mp-team-n" value={name} maxLength={200} onChange={(e) => setName(e.target.value)} placeholder={`Team: ${o.title}`} /></div>}
              </>}
      </form>
      <AskPeople id={o.id} state={asks} />
    </BottomSheet>
  );
}
