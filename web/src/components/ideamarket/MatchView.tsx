"use client";
import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { ConfirmButton } from "@/components/Confirm";
import { CardTitle, toast } from "@/components/kit";
import { Glyph } from "@/components/Glyph";
import { PageHeader } from "@/components/ui";
import { ideaMarket, type IdeaMatch } from "@/lib/api/ideamarket";
import type { GlyphName } from "@/lib/glyphs";
import { formatDate } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { Facts, money, NextStep, Person, Problem, Steps, useAction, usePersonName, One } from "@/components/deals/parts";
import { LegalNotice } from "./IdeaForm";
import { TermsFields, TermsList, useTerms } from "./TermsFields";
import { dealOver, iSigned, isOpen, matchSteps, matchStatus, myTurn, nextWords, overlapWords } from "./words";
import { MoneySafety } from "@/components/MoneySafety";
import { ReportContent } from "@/components/ReportContent";

type Change = (m: IdeaMatch) => void;
const POLL_MS = 8000;

/** Read the exact text, tick, sign. The hash of the text on screen goes with the signature. */
export function Agreement({ m, onChange }: { m: IdeaMatch; onChange: Change }) {
  const [read, setRead] = useState(false);
  const a = useAction();
  const mayI = m.status === "accepted" && !iSigned(m);
  const who = (role: "owner" | "builder") => (m.role === role ? "You" : role === "owner" ? "The originator" : "The builder");
  return (
    <section className="card stack" aria-label="Idea Agreement" id="agreement">
      <CardTitle as="h2">Idea Agreement</CardTitle>
      <div className="row small" role="status">
        <span>{m.owner_signed ? <Glyph k="done" size="sm" /> : <Glyph k="wait" size="sm" />} {who("owner")} {m.owner_signed ? (m.role === "owner" ? "have signed" : "has signed") : (m.role === "owner" ? "have not signed" : "has not signed")}</span>
        <span>{m.builder_signed ? <Glyph k="done" size="sm" /> : <Glyph k="wait" size="sm" />} {who("builder")} {m.builder_signed ? (m.role === "builder" ? "have signed" : "has signed") : (m.role === "builder" ? "have not signed" : "has not signed")}</span>
      </div>
      {/* a scrollable region needs keyboard focus */}
      <pre className="deal-agreement deal-seal" tabIndex={0} role="region" aria-label="Text of the agreement">{m.agreement}</pre>
      {mayI && (
        <>
          <label className="check"><input type="checkbox" checked={read} onChange={(e) => setRead(e.target.checked)} /> <span>I have read this text and agree to it.</span></label>
          <Problem error={a.error} />
          {a.error && /changed/.test(a.error) && <div><button type="button" className="btn btn-sm" onClick={() => void a.run(async () => { setRead(false); onChange(await ideaMarket.match(m.id)); })}>Show the new text</button></div>}
          <div>{read ? <ConfirmButton className="deal-go" danger={false} label="Sign the agreement" yesLabel="Sign" question="When both have signed, the idea is opened to the builder. A signed agreement cannot be taken back here."
            onConfirm={async () => { await a.run(async () => onChange(await ideaMarket.sign(m.id, m.agreement_sha256 ?? ""))); }} />
            : <button type="button" className="btn btn-primary" disabled>Sign the agreement</button>}</div>
        </>)}
    </section>
  );
}

function TermsBox({ m, onChange }: { m: IdeaMatch; onChange: Change }) {
  const [edit, setEdit] = useState(false);
  const can = m.status === "proposed" || m.status === "accepted";
  return (
    <section className="card stack" aria-label="Terms">
      <CardTitle as="h2">Terms</CardTitle>
      {edit ? <TermsEditor m={m} onChange={onChange} close={() => setEdit(false)} /> : (
        <>
          <TermsList terms={m.terms} />
          <p className="small muted" style={{ margin: 0 }}>{m.status === "signed" ? "Signed by both. They cannot change here." : `Last set by ${m.terms_by_me ? "you" : "the other side"}.`}</p>
          {can && <div><button type="button" className="btn btn-sm" onClick={() => setEdit(true)}>Suggest other terms</button></div>}
        </>)}
    </section>
  );
}
function TermsEditor({ m, onChange, close }: { m: IdeaMatch; onChange: Change; close: () => void }) {
  const t = useTerms(m.terms);
  const a = useAction();
  async function submit(e: FormEvent) {
    e.preventDefault();
    const terms = t.read();
    if (typeof terms === "string") { a.setError(terms); return; }
    if (await a.run(async () => onChange(await ideaMarket.changeTerms(m.id, terms)))) { toast("New terms sent"); close(); }
  }
  return (
    <form className="stack" onSubmit={(e) => void submit(e)} aria-label="Suggest other terms" noValidate>
      {(m.owner_signed || m.builder_signed) && <p className="alert alert-warning" role="note" style={{ margin: 0 }}>Someone has already signed. Changing the terms takes that signature back.</p>}
      <TermsFields draft={t.draft} set={(p) => { a.setError(null); t.set(p); }} idp="mt" />
      <Problem error={a.error} />
      <div className="row"><button className="btn btn-primary btn-sm" type="submit" disabled={a.busy}>{a.busy ? "Sending…" : "Send these terms"}</button><button type="button" className="btn btn-sm btn-ghost" onClick={close}>Keep the current terms</button></div>
    </form>
  );
}

/** After both have signed: compare the idea with the builder's own earlier work, once. */
export function Overlap({ m, onChange }: { m: IdeaMatch; onChange: Change }) {
  const [text, setText] = useState("");
  const a = useAction();
  if (m.status !== "signed") return null;
  if (m.overlap_check === "done") return <section className="card stack" aria-label="Overlap check"><CardTitle as="h2">Overlap with earlier work</CardTitle><p style={{ margin: 0 }}>{overlapWords(m.overlap)}</p><p className="small muted" style={{ margin: 0 }}>A hint from an AI model, not proof. The texts it read were erased.</p></section>;
  if (m.role === "owner" || m.overlap_available === false) return null;
  return (
    <form className="card stack" aria-label="Overlap check" onSubmit={(e) => { e.preventDefault(); void a.run(async () => onChange(await ideaMarket.overlap(m.id, text.trim()))); }}>
      <CardTitle as="h2">Did you already work on this?</CardTitle>
      <p className="small" style={{ margin: 0 }}>Optional. Paste notes you made before you read this idea. An AI model compares them with the idea in a closed session and answers one question: do they already describe the same core idea? You both see the answer; nobody sees your notes, and they are erased.</p>
      <div className="field"><label htmlFor="ov-text">Your earlier notes</label><textarea id="ov-text" rows={5} maxLength={20_000} value={text} onChange={(e) => setText(e.target.value)} /></div>
      {m.overlap_check === "failed" && !a.error && <p className="notice" role="status">The last try did not finish. You can try again.</p>}
      <Problem error={a.error} />
      <div><button className="btn btn-sm" type="submit" disabled={!text.trim() || a.busy}>{a.busy ? "Comparing…" : "Run overlap check"}</button></div>
      <p className="small muted" style={{ margin: 0 }}>You can run it once.</p>
    </form>
  );
}

/** The one-off payment both signed: opens the Deal Card. */
export function Payment({ m, onChange }: { m: IdeaMatch; onChange: Change }) {
  const a = useAction();
  const amount = m.terms?.amount_minor;
  if (m.status !== "signed" || !amount) return null;
  const price = money(amount, m.terms?.currency ?? "USD");
  const again = m.deal_state === "cancelled";
  const buyer = m.role === "builder";
  const link = m.deal_id && !again ? `/escrow/${encodeURIComponent(m.deal_id)}` : null;
  return (
    <section className="card stack" aria-label="One-off payment">
      <CardTitle as="h2">One-off payment</CardTitle>
      <p style={{ margin: 0 }}><span className="deal-price">{price}</span> {buyer ? "from you to the originator" : "from the builder to you"}</p>
      {!m.payments_available ? <p className="notice" role="status">Payments are not open yet. Your agreement stands, and the payment can be made here later.</p>
        : link ? <><p className="small" style={{ margin: 0 }}>{dealOver(m) ? "This payment is complete." : buyer ? "Sign and pay on the Deal Card. The card partner holds the payment until it is accepted." : "The builder signs and pays on the Deal Card. Set up your payout account there."}</p><div><Link className="btn btn-primary" href={link}>Open the Deal Card</Link></div></>
          : <><p className="small" style={{ margin: 0 }}>{again ? "The earlier Deal Card was cancelled." : "The payment goes through a Deal Card with the amount you both signed."} Nothing is paid yet.</p><Problem error={a.error} />
            <div><button type="button" className="btn btn-primary" disabled={a.busy} onClick={() => void a.run(async () => onChange(await ideaMarket.deal(m.id)))}>{a.busy ? "Opening…" : again ? "Open a new Deal Card" : "Open a Deal Card"}</button></div></>}
    </section>
  );
}

/** Answers that fit the state: yes or no for the originator, an offer for an invited builder, stepping back. */
export function Answer({ m, onChange }: { m: IdeaMatch; onChange: Change }) {
  const [pitch, setPitch] = useState("");
  const a = useAction();
  const go = (fn: () => Promise<IdeaMatch>) => a.run(async () => onChange(await fn()));
  if (!isOpen(m)) return null;
  const owner = m.role === "owner";
  return (
    <div className="stack">
      {m.status === "invited" && !owner && (
        <div className="field"><label htmlFor="iv-pitch">What you would bring</label><textarea id="iv-pitch" rows={3} maxLength={4000} value={pitch} onChange={(e) => setPitch(e.target.value)} /></div>)}
      <Problem error={a.error} />
      <div className="row">
        {m.status === "proposed" && owner && <button type="button" className="btn btn-primary" disabled={a.busy} onClick={() => void go(() => ideaMarket.accept(m.id))}>Yes, go on to the agreement</button>}
        {m.status === "invited" && !owner && <button type="button" className="btn btn-primary" disabled={a.busy || !pitch.trim()} onClick={() => void go(() => ideaMarket.interest(m.idea_id, pitch.trim()))}>I am interested</button>}
        {m.status === "accepted" && !iSigned(m) && <a className="btn btn-primary" href="#agreement">Read the agreement</a>}
        {owner ? <ConfirmButton label={m.status === "invited" ? "Take the invitation back" : m.status === "proposed" ? "No, thank you" : "Stop this match"} yesLabel="Yes, end it" question="This ends the match with this builder. Your idea stays sealed." onConfirm={async () => { await go(() => ideaMarket.decline(m.id)); }} />
          : <ConfirmButton label={m.status === "invited" ? "No, thank you" : "Step back"} yesLabel="Yes, end it" question="This ends the match. Nothing you have signed so far counts." onConfirm={async () => { await go(() => ideaMarket.stepBack(m.id)); }} />}
      </div>
    </div>
  );
}

const LOOK: Record<string, GlyphName> = { invited: "send", proposed: "bond", accepted: "write", signed: "done" };

function Body({ m, onChange }: { m: IdeaMatch; onChange: Change }) {
  const found = usePersonName(m.role === "owner" ? m.builder_id : m.owner_id);
  const other = found === "A member" ? (m.role === "owner" ? "the builder" : "the originator") : found;
  const w = nextWords(m, other);
  const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
  return (
    <div className="deal-cols">
      <div className="stack">
        <NextStep title={cap(w.title)} text={cap(w.text)} tone={m.status === "signed" ? "good" : !isOpen(m) ? "ended" : myTurn(m) ? "turn" : "wait"} glyph={LOOK[m.status] ?? "stop"}>
          <Answer m={m} onChange={onChange} />
          {m.status === "signed" && <div><Link className="btn btn-primary" href={`/idea-market/${encodeURIComponent(m.idea_id)}`}>{m.role === "builder" ? "Read the full idea" : "Open your idea"}</Link></div>}
        </NextStep>
        <Payment m={m} onChange={onChange} />
        {m.status !== "signed" && m.idea?.teaser && <section className="card stack" aria-label="Teaser"><CardTitle as="h2">The teaser</CardTitle><p className="deal-text" style={{ margin: 0 }}>{m.idea.teaser}</p></section>}
        {m.pitch && <section className="card stack" aria-label="The offer"><CardTitle as="h2">{m.role === "owner" ? "What the builder would bring" : "What you offered"}</CardTitle><p className="deal-text" style={{ margin: 0 }}>{m.pitch}</p></section>}
        <MoneySafety />
        {m.pitch && <div><ReportContent surface="ideamarket:pitch" id={m.id} what="this offer" mine={m.role !== "owner"} /></div>}
        {(isOpen(m) || m.status === "signed") && <TermsBox m={m} onChange={onChange} />}
        {(m.status === "accepted" || m.status === "signed") && <Agreement m={m} onChange={onChange} />}
        <Overlap m={m} onChange={onChange} />
      </div>
      <div className="stack">
        <section className="card stack" aria-label="Progress"><CardTitle as="h2">Progress</CardTitle><Steps label="Progress" items={matchSteps(m)} /></section>
        <section className="card" aria-label="Details"><Facts items={[
          ["Idea", <Link key="i" href={`/idea-market/${encodeURIComponent(m.idea_id)}`}>{m.idea?.title ?? "Idea"}</Link>],
          [m.role === "owner" ? "Builder" : "Originator", <Person key="p" id={m.role === "owner" ? m.builder_id : m.owner_id} />],
          ["Opened by the builder", m.reads ? (m.reads.count ? `${m.reads.count} time${m.reads.count === 1 ? "" : "s"}${m.reads.first_at ? `, first ${formatDate(m.reads.first_at)}` : ""}` : "Not yet") : null],
        ]} /></section>
        <LegalNotice />
      </div>
    </div>
  );
}

export function MatchView({ id }: { id: string }) {
  const state = useApi(() => ideaMarket.match(id), [id]);
  const { data: m, reload } = state;
  const waiting = !!m && isOpen(m) && !myTurn(m);
  useEffect(() => {
    if (!waiting) return;
    const t = setInterval(() => { if (document.visibilityState !== "hidden") reload(); }, POLL_MS);
    return () => clearInterval(t);
  }, [waiting, reload]);
  return (
    <>
      <PageHeader title={m?.idea?.title ?? "Match"} topBarTitle="Match" showTitleOnPhone back={{ href: "/idea-market?tab=matches", label: "Matches" }} actions={m ? <span className="tag tag-status">{matchStatus(m)}</span> : undefined} />
      <One state={state} title="This match is not here" back={{ href: "/idea-market?tab=matches", label: "My matches" }}>{(d) => <Body m={d} onChange={state.setData} />}</One>
    </>
  );
}
