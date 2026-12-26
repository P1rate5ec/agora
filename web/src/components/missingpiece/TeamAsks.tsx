"use client";
// "Ask people who fit": private asks for a team, from both sides. Nobody is named before they say they are interested.
import { useState } from "react";
import { CardTitle, SectionHeading, Skeleton, toast } from "@/components/kit";
import { StatusTag } from "@/components/ui";
import { opportunities, type SentAsk, type TeamAsk, type TeamAsks } from "@/lib/api/missingpiece";
import { formatDay } from "@/lib/format";
import { When } from "@/lib/format/When";
import type { ApiState } from "@/lib/useApi";
import { errText, OutLink, PersonLine, PlainText, useAct } from "./common";
import { OPP_KIND_LABELS, TeamSheet } from "./OpportunityCard";
import { ReportContent } from "@/components/ReportContent";

const people = (n: number) => (n === 1 ? "1 person" : `${n} people`);

/** What came of asking: how many, how many said yes, and when more can be asked. Never who said no. */
function askedLine(a: TeamAsks): string {
  const next = a.next_ask_at ? ` You can ask a few more from ${formatDay(a.next_ask_at)}.` : "";
  return `You asked ${people(a.asked)}. ${a.interested.length ? `${people(a.interested.length)} said yes.` : "No answer yet."}${next}`;
}

/** Inside "Find a team": ask people whose public profile does not say that they fit. */
export function AskPeople({ id, state }: { id: string; state: ApiState<TeamAsks> }) {
  const [busy, act] = useAct();
  const a = state.data;
  if (state.error) return <p className="mp-err" role="alert">{errText(new Error(state.error))}</p>;
  if (!a) return <Skeleton variant="row" count={1} label="Loading who you asked" />;
  const ask = () => act(async () => {
    const now = await opportunities.ask(id);
    state.setData(now);
    const n = now.asked - a.asked;
    toast(n > 0 ? { message: `We asked ${people(n)}.`, tone: "success" } : { message: "Nobody else who fits can be asked right now. Try again in a few days." });
  });
  return (
    <section className="mp-section" aria-labelledby={`ask-${id}`}>
      <SectionHeading id={`ask-${id}`} glyph="help">Ask people who fit</SectionHeading>
      <p className="small muted">Many members keep their profile to themselves. We can ask up to 5 of those whose work fits. You see a name only when that person says they are interested.</p>
      {a.asked > 0 && <p role="status" className="small">{askedLine(a)}</p>}
      {a.can_ask && <div className="mp-acts"><button type="button" className="btn" disabled={busy} onClick={() => void ask()}>{busy ? "Asking…" : a.asked ? "Ask a few more" : "Ask them for me"}</button></div>}
    </section>
  );
}

/** "Your teams": calls I asked people about, with the ones who are interested. */
export function SentAsks({ items, onChange }: { items: SentAsk[]; onChange: () => void }) {
  const [open, setOpen] = useState<SentAsk | null>(null);
  if (!items.length) return null;
  return (
    <section className="mp-section" aria-labelledby="mp-asked">
      <SectionHeading id="mp-asked" glyph="help">People you asked</SectionHeading>
      <ul className="mp-list">{items.map((a) => (
        <li key={a.opportunity_id} className="card mp-card">
          <CardTitle>{a.opportunity.title}</CardTitle>
          <p className="mp-meta">{askedLine(a)}</p>
          {a.interested.length > 0 && <ul className="mp-list" aria-label={`Interested in ${a.opportunity.title}`}>{a.interested.map((p) => (
            <li key={p.user_id} className="mp-row"><PersonLine id={p.user_id} name={p.display_name}>{p.why}</PersonLine>
              <StatusTag status={p.invited ? "accepted" : "pending"} label={p.invited ? "Invited" : "Interested"} /></li>))}</ul>}
          <div className="mp-acts">
            <button type="button" className={`btn btn-sm${a.interested.some((p) => !p.invited) ? " btn-primary" : ""}`} onClick={() => setOpen(a)}>
              {a.interested.some((p) => !p.invited) ? "Invite them" : "Find more people"}</button>
          </div>
        </li>))}</ul>
      {open && <TeamSheet o={open.opportunity} onClose={() => { setOpen(null); onChange(); }} onDone={() => { setOpen(null); onChange(); }} />}
    </section>
  );
}

/** "Team invites": would you be interested? Saying nothing is fine too. */
export function ReceivedAsks({ items, onChange }: { items: TeamAsk[]; onChange: () => void }) {
  const [busy, act] = useAct();
  if (!items.length) return null;
  const answer = async (a: TeamAsk, yes: boolean) => {
    if (await act(() => opportunities.answerAsk(a.ask_id, yes), yes ? `${a.asker_name} now sees your name and can invite you.` : "Taken off your list. They are not told.")) onChange();
  };
  return (
    <section className="mp-section" aria-labelledby="mp-asks-in">
      <SectionHeading id="mp-asks-in" glyph="help">Would you be interested?</SectionHeading>
      <p className="small muted">These people look for a team and your work fits. Nobody learns that you were asked until you say yes.</p>
      <ul className="mp-list">{items.map((a) => (
        <li key={a.ask_id} className="card mp-card">
          <PersonLine id={a.asker_id} name={a.asker_name}>is looking for a team · <When at={a.created_at} /></PersonLine>
          <CardTitle>{a.opportunity.title}</CardTitle>
          <p className="mp-meta">{OPP_KIND_LABELS[a.opportunity.kind] ?? "Other"}{a.opportunity.deadline && <> · deadline <When at={a.opportunity.deadline} day /></>}</p>
          <PlainText text={a.opportunity.description} clamp />
          <div><ReportContent surface="missingpiece:ask" id={a.ask_id} what="this message" /></div>
          {a.why && <p className="mp-why">{a.why}</p>}
          {a.opportunity.url && <p className="mp-text"><OutLink url={a.opportunity.url} label="Read the call" /></p>}
          {a.status === "interested" ? (
            <div className="mp-acts"><StatusTag status="accepted" label="You said yes" />
              <button type="button" className="btn btn-sm btn-ghost" disabled={busy} onClick={() => void answer(a, false)}>No longer interested</button></div>
          ) : (
            <div className="mp-acts">
              <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={() => void answer(a, true)}>I&apos;m interested</button>
              <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void answer(a, false)}>Not for me</button>
            </div>
          )}
        </li>))}</ul>
    </section>
  );
}
