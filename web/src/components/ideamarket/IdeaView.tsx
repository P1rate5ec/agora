"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { ConfirmButton } from "@/components/Confirm";
import { CardTitle, EmptyState, SegmentedControl, toast } from "@/components/kit";
import { Async, PageHeader } from "@/components/ui";
import { ideaMarket, PUBLIC_WARNING, type IdeaDetailWire, type IdeaMatch } from "@/lib/api/ideamarket";
import { formatDay } from "@/lib/format";
import { useApi, type ApiState } from "@/lib/useApi";
import { Technical } from "@/components/evidence/parts";
import { PublishButton } from "@/components/evidence/PublicNote";
import { Facts, NextStep, Person, Problem, ReportButton, useAction, One } from "@/components/deals/parts";
import { MatchCard, ScoreSummary } from "./Cards";
import { LegalNotice } from "./IdeaForm";
import { TermsList } from "./TermsFields";
import { IDEA_STATUS, isOpen } from "./words";

const BACK = { href: "/idea-market", label: "Idea Market" };
type MatchState = ApiState<{ items: IdeaMatch[] }>;

const ASPECTS = [
  { k: "novelty", label: "Novelty", low: "1 = known", high: "5 = new to me" },
  { k: "specificity", label: "Specificity", low: "1 = vague", high: "5 = precise" },
  { k: "feasibility", label: "Feasibility", low: "1 = unlikely", high: "5 = could be built now" },
] as const;

export function ScoreForm({ d, onDone }: { d: IdeaDetailWire; onDone: () => void }) {
  const was = d.my_score;
  const [v, setV] = useState({ novelty: was?.novelty ?? 0, specificity: was?.specificity ?? 0, feasibility: was?.feasibility ?? 0 });
  const [note, setNote] = useState(was?.note ?? "");
  const a = useAction();
  if (!d.can_score) return <p className="small muted" style={{ margin: 0 }}>{d.score_block ? `You cannot score this idea: ${d.score_block}.` : "You cannot score this idea."}</p>;
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!v.novelty || !v.specificity || !v.feasibility) { a.setError("Choose a number from 1 to 5 for each of the three."); return; }
    if (await a.run(() => ideaMarket.score(d.id, { ...v, ...(note.trim() ? { note: note.trim() } : {}) }))) { toast(was ? "Score updated" : "Score sent"); onDone(); }
  }
  return (
    <form className="stack" onSubmit={(e) => void submit(e)} aria-label="Score this idea">
      {was && !was.current && <p className="notice" role="note">The teaser has changed since you scored it, so your earlier score no longer counts.</p>}
      {ASPECTS.map(({ k, label, low, high }) => (
        <div className="field" key={k}><span className="small"><strong>{label}</strong> <span className="muted">{low}, {high}</span></span>
          <SegmentedControl label={label} value={String(v[k])} onChange={(x) => { a.setError(null); setV({ ...v, [k]: Number(x) }); }} options={[1, 2, 3, 4, 5].map((n) => ({ value: String(n), label: String(n), name: `${n} of 5` }))} /></div>))}
      <div className="field"><label htmlFor="sc-note">Note for the originator (optional)</label><textarea id="sc-note" rows={2} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
        <span className="hint">They read it without your name.</span></div>
      <Problem error={a.error} />
      <div className="row"><button className="btn btn-sm btn-primary" type="submit" disabled={a.busy}>{a.busy ? "Sending…" : was ? "Update my score" : "Send score"}</button>
        {was && <ConfirmButton label="Remove my score" yesLabel="Remove" question="Remove your score and note?" onConfirm={async () => { if (await a.run(() => ideaMarket.removeScore(d.id))) onDone(); }} />}</div>
    </form>
  );
}

function OfferBox({ d, matches }: { d: IdeaDetailWire; matches: MatchState }) {
  const [pitch, setPitch] = useState("");
  const a = useAction();
  const router = useRouter();
  const mine = matches.data?.items.find((m) => isOpen(m) || m.status === "signed");
  if (d.matching_enabled === false) return <section className="card"><p className="muted" style={{ margin: 0 }}>Matching with builders is not open yet.</p></section>;
  if (mine) {
    const invited = mine.status === "invited";
    return <NextStep tone={invited ? "turn" : "wait"} glyph="bond" title={invited ? "You are invited to build this" : "You have a match on this idea"} text={invited ? "Read the teaser and the terms, then answer." : "Everything about it is on one page."}>
      <div><Link className="btn btn-primary" href={`/idea-market/matches/${encodeURIComponent(mine.id)}`}>{invited ? "Read and answer" : "Open the match"}</Link></div></NextStep>;
  }
  if (d.status !== "sealed") return <section className="card"><p className="muted" style={{ margin: 0 }}>This idea has a builder and is not looking for another one now.</p></section>;
  async function send(e: FormEvent) {
    e.preventDefault();
    await a.run(async () => { const m = await ideaMarket.interest(d.id, pitch.trim()); router.push(`/idea-market/matches/${encodeURIComponent(m.id)}`); });
  }
  return (
    <form className="card stack" onSubmit={(e) => void send(e)} aria-label="I can build this">
      <CardTitle as="h2">Can you build this?</CardTitle>
      <p className="small" style={{ margin: 0 }}>Tell the originator what you would bring. If they say yes, you both sign the Idea Agreement, and then the idea is opened to you.</p>
      <div className="field"><label htmlFor="ib-pitch">What you would bring</label><textarea id="ib-pitch" rows={4} maxLength={4000} value={pitch} onChange={(e) => setPitch(e.target.value)} /></div>
      <Problem error={a.error} />
      <div><button className="btn btn-primary" type="submit" disabled={!pitch.trim() || a.busy}>{a.busy ? "Sending…" : "I can build this"}</button></div>
    </form>
  );
}

function PriorArtBox({ d, onDone }: { d: IdeaDetailWire; onDone: () => void }) {
  const a = useAction();
  const pa = d.prior_art;
  return (
    <section className="card stack" aria-label="Similar ideas">
      <CardTitle as="h2">Similar ideas on Agora</CardTitle>
      {pa ? (
        <>
          <p style={{ margin: 0 }}>{pa.similar.length ? `${Math.round(pa.novelty * 100)}% different from the closest teaser.` : "No similar teaser found."}{pa.checked_at ? <span className="muted"> Checked {formatDay(pa.checked_at)}.</span> : null}</p>
          {pa.similar.length > 0 && <ul style={{ margin: 0, paddingLeft: 18 }}>{pa.similar.map((x, i) => {
            const id = x.source.startsWith("agora:idea:") ? x.source.slice("agora:idea:".length) : "";
            return <li key={i}>{id ? <Link href={`/idea-market/${encodeURIComponent(id)}`}>{x.title}</Link> : x.title} <span className="muted">({Math.round(x.score * 100)}% alike)</span></li>;
          })}</ul>}
        </>
      ) : d.mine ? null : <p className="muted" style={{ margin: 0 }}>The originator has not run this check.</p>}
      <p className="small muted" style={{ margin: 0 }}>An automatic comparison of the public teasers only. It is not a prior-art or patent search.</p>
      <Problem error={a.error} />
      {d.mine && d.status !== "withdrawn" && d.status !== "private" && <div><button className="btn btn-sm" type="button" disabled={a.busy} onClick={() => void a.run(() => ideaMarket.priorArt(d.id)).then((good) => good && onDone())}>{a.busy ? "Comparing…" : pa ? "Compare again" : "Compare with other ideas"}</button></div>}
    </section>
  );
}

function Notes({ id }: { id: string }) {
  const s = useApi(() => ideaMarket.scoresReceived(id), [id]);
  const rows = (s.data?.items ?? []).filter((x) => x.note);
  if (!rows.length) return null;
  return (
    <div className="stack"><h3 style={{ margin: 0 }}>What they wrote to you</h3>
      <ul className="deal-list" aria-label="Notes from scorers">{rows.map((x, i) => <li key={i} className="deal-seal"><p className="deal-text" style={{ margin: 0 }}>{x.note}</p><p className="small muted" style={{ margin: 0 }}>Novelty {x.novelty}, specificity {x.specificity}, feasibility {x.feasibility}{x.current ? "" : " · about the earlier teaser"}</p></li>)}</ul></div>
  );
}

function Builders({ d, matches }: { d: IdeaDetailWire; matches: MatchState }) {
  const [open, setOpen] = useState(false);
  const people = useApi(() => (open ? ideaMarket.builders(d.id) : Promise.resolve({ items: [] })), [open, d.id]);
  const a = useAction();
  return (
    <section className="card stack" aria-label="Builders">
      <CardTitle as="h2">Builders</CardTitle>
      <Async state={matches} empty={(x) => x.items.length === 0} emptyState={<p className="muted" style={{ margin: 0 }}>Nobody has offered yet. You get a notification when someone does.</p>}>
        {(x) => <ul className="deal-list" aria-label="Matches on this idea">{x.items.map((m) => <li key={m.id}><MatchCard m={m} showIdea={false} /></li>)}</ul>}
      </Async>
      {d.status === "sealed" && !open && <div><button type="button" className="btn btn-sm" onClick={() => setOpen(true)}>Find people to invite</button></div>}
      {open && (
        <div className="stack">
          <p className="small muted" style={{ margin: 0 }}>Found with your title, teaser and fields. The sealed text is not used, and an invitation shows only the public part.</p>
          <Problem error={a.error} />
          <Async state={people} empty={(x) => x.items.length === 0} emptyState={<EmptyState compact glyph="seek" title="Nobody fits yet" text="A clearer teaser or more fields can help." />}>
            {(x) => <ul className="deal-claims" aria-label="People you can invite">{x.items.map((s) => (
              <li key={s.user_id}><span className="grow"><Person id={s.user_id} />{s.why && <span className="small muted" style={{ display: "block" }}>{s.why}</span>}</span>
                <button type="button" className="btn btn-sm" disabled={a.busy} onClick={() => void a.run(async () => {
                  await ideaMarket.invite(d.id, s.user_id);
                  toast("Invitation sent");
                  people.setData((cur) => ({ items: (cur?.items ?? []).filter((y) => y.user_id !== s.user_id) }));
                  matches.reload();
                })}>Invite</button></li>))}</ul>}
          </Async>
        </div>)}
    </section>
  );
}

function OwnerBox({ d, reload }: { d: IdeaDetailWire; reload: () => void }) {
  const a = useAction();
  const act = async (fn: () => Promise<unknown>) => { if (await a.run(fn)) reload(); };
  return (
    <section className="card stack" aria-label="Manage this idea">
      <CardTitle as="h2">Your idea</CardTitle>
      <p className="small" style={{ margin: 0 }}>{d.status === "private" ? "Only you can see this. Post it when you want scores or a builder." : d.status === "sealed" ? "Members can read the teaser, score it and offer to build it." : d.status === "matched" ? "You have a builder. The idea takes no new offers." : "Only you, and builders who already signed, can see it."}</p>
      <div className="row">
        {d.status !== "withdrawn" && <Link className="btn btn-sm" href={`/idea-market/${encodeURIComponent(d.id)}/edit`}>Edit teaser and terms</Link>}
        {d.status === "matched" && <ConfirmButton label="Look for another builder" danger={false} yesLabel="Open it again" question="Your signed agreement stays as it is. Others can offer to build the idea too." onConfirm={() => act(() => ideaMarket.reopen(d.id))} />}
        {(d.status === "private" || d.status === "withdrawn") && <PublishButton label={d.status === "private" ? "Post it on the market" : "Put it back on the market"} yesLabel="Make it public" className="btn btn-sm btn-primary" busy={a.busy} warning={d.public_warning ?? PUBLIC_WARNING}
          onYes={() => act(() => (d.status === "private" ? ideaMarket.publish(d.id, true) : ideaMarket.reopen(d.id, true)))} />}
        {d.status !== "withdrawn" && d.status !== "private" && <ConfirmButton label="Withdraw" yesLabel="Withdraw the idea" question="It disappears for everyone else and unsigned matches end. A builder who has signed can still read it." onConfirm={() => act(() => ideaMarket.withdraw(d.id))} />}
      </div>
      <Problem error={a.error} />
    </section>
  );
}

function Body({ d, state }: { d: IdeaDetailWire; state: ApiState<IdeaDetailWire> }) {
  const matches = useApi(() => (d.matching_enabled === false ? Promise.resolve({ items: [] }) : ideaMarket.matches(d.id)), [d.id, d.matching_enabled]);
  const reload = () => { state.reload(); matches.reload(); };
  return (
    <div className="deal-cols">
      <div className="stack">
        <section className="card stack" aria-label="Teaser">
          <p className="deal-text" style={{ margin: 0 }}>{d.teaser}</p>
          <div className="row">{d.fields.map((f) => <span key={f} className="tag">{f}</span>)}</div>
        </section>
        <section className="card stack" aria-label="The full idea">
          <CardTitle as="h2">The full idea</CardTitle>
          {d.full_text_visible && d.full_text
            ? <><div className="deal-seal deal-text">{d.full_text}</div><p className="small muted" style={{ margin: 0 }}>{d.mine ? "Only you can read this, and builders after both of you have signed." : "Opened to you under the signed Idea Agreement. Keep it confidential."}</p>
              {d.sha256 && d.secret_code && <Technical rows={[["Sealed fingerprint", d.sha256], ["Secret code", d.secret_code]]} />}</>
            : <p className="muted" style={{ margin: 0 }}>Sealed. It is opened to a builder when both have signed the Idea Agreement.</p>}
        </section>
        {d.mine && d.status !== "private" && <Builders d={d} matches={matches} />}
        {d.status !== "private" && <section className="card stack" aria-label="Expert scores">
          <CardTitle as="h2">Scores</CardTitle>
          <ScoreSummary scores={d.scores} />
          {d.mine ? <Notes id={d.id} /> : <ScoreForm key={`${d.version}-${d.my_score?.updated_at}`} d={d} onDone={state.reload} />}
        </section>}
        {d.status !== "private" && <PriorArtBox d={d} onDone={state.reload} />}
      </div>
      <div className="stack">
        {d.mine ? <OwnerBox d={d} reload={reload} /> : <OfferBox d={d} matches={matches} />}
        <section className="card stack" aria-label="Terms"><CardTitle as="h2">{d.mine ? "Your terms" : "The originator asks for"}</CardTitle><TermsList terms={d.terms} /><p className="small muted" style={{ margin: 0 }}>Both sides can suggest changes before signing. There is no equity.</p></section>
        <section className="card" aria-label="Details"><Facts items={[
          ["Originator", d.mine || !d.owner_id ? null : <Person key="o" id={d.owner_id} />], ["Sealed", d.created_at ? formatDay(d.created_at) : ""],
        ]} /></section>
        <LegalNotice />
      </div>
    </div>
  );
}

export function IdeaView({ id }: { id: string }) {
  const state = useApi(() => ideaMarket.get(id), [id]);
  const d = state.data;
  return (
    <>
      <PageHeader title={d?.title ?? "Idea"} topBarTitle="Idea" showTitleOnPhone back={BACK}
        actions={d ? <><span className="tag tag-status">{IDEA_STATUS[d.status] ?? d.status}</span>{!d.mine && <ReportButton what="this idea" send={(r, x) => ideaMarket.report(id, r, x)} />}</> : undefined} />
      <One state={state} title="This idea is not here" back={{ href: "/idea-market", label: "Look at other ideas" }}>{(x) => <Body d={x} state={state} />}</One>
    </>
  );
}
