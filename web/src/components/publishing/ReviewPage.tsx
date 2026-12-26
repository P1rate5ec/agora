"use client";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { publishing, type Invitation, type Recommendation, type ReviewDraft } from "@/lib/api/publishing";
import { formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { SectionHeading } from "@/components/kit";
import { Reader } from "./Reader";
import { Doi, Problem, ReviewCard, useAct } from "./parts";
import { INVITATION, RECOMMENDATION } from "./words";
import { ReportContent } from "@/components/ReportContent";

const EMPTY: ReviewDraft = { recommendation: "", summary: "", strengths: "", weaknesses: "", comments: "" };
const PARTS = [["summary", "Summary", "What the paper does and whether the main claim holds, in your words.", 5], ["strengths", "Strengths", "What is good and should stay.", 3],
  ["weaknesses", "Weaknesses", "What is missing, wrong or unclear.", 3], ["comments", "Comments for the authors", "Details, questions and suggestions.", 6]] as const;
type Props = { inv: Invitation; reload: () => void };

function NameChoice({ anonymous, set, locked }: { anonymous: boolean; set: (v: boolean) => void; locked: boolean }) {
  if (locked) return <p className="notice" role="note">You reviewed an earlier round of this paper anonymously, so this review stays anonymous too.</p>;
  return (
    <fieldset className="pub-choices">
      <legend className="pub-label">Your name on the review</legend>
      <label className="pub-choice"><input type="radio" name="sign" checked={!anonymous} onChange={() => set(false)} /><span><strong>Sign it</strong><span>Your name is public with the review.</span></span></label>
      <label className="pub-choice"><input type="radio" name="sign" checked={anonymous} onChange={() => set(true)} /><span><strong>Stay anonymous</strong><span>The authors and the public see &ldquo;Reviewer 1&rdquo; or similar.</span></span></label>
    </fieldset>
  );
}
function AnonymityNote() {
  return <p className="small muted">What anonymous means here: Agora shows your name to nobody but you, in any list, message or download. The person who invited you knows they asked you, and with few reviewers they may guess. Your style can also give you away. You can still switch to anonymous later, but never back to signed.</p>;
}

function Answer({ inv, reload }: Props) {
  const { busy, error, run } = useAct();
  const [anonymous, setAnonymous] = useState(inv.anonymous);
  return (
    <section className="card stack pub-now" aria-label="Your answer">
      <SectionHeading glyph="point">Will you review it?</SectionHeading>
      <p>If you say yes, you can read the full text and have until {inv.due_at ? formatDay(inv.due_at) : "the round ends"}. Saying no is fine and needs no reason. The authors see only how many reviews are in and whether anyone is still working on one.</p>
      <NameChoice anonymous={anonymous} set={setAnonymous} locked={inv.anonymous} />
      <AnonymityNote />
      <Problem text={error} />
      <div className="row">
        <button type="button" className="btn btn-primary" disabled={busy} onClick={() => run(async () => { await publishing.respond(inv.id, true, anonymous); reload(); }, "Thank you. You can start reading.")}>Yes, I will review it</button>
        <button type="button" className="btn" disabled={busy} onClick={() => run(async () => { await publishing.respond(inv.id, false, false); reload(); })}>No, thank you</button>
      </div>
    </section>
  );
}

function WriteReview({ inv, reload }: Props) {
  const { busy, error, run } = useAct();
  const [d, setD] = useState<ReviewDraft>({ ...EMPTY, ...inv.draft });
  const [anonymous, setAnonymous] = useState(inv.anonymous);
  const [orcid, setOrcid] = useState(false);
  const [saved, setSaved] = useState(inv.draft ? "Draft saved" : "");
  const last = useRef(JSON.stringify({ ...EMPTY, ...inv.draft }));
  const sending = useRef(false);
  useEffect(() => {  // save quietly a moment after typing stops
    const now = JSON.stringify(d);
    if (now === last.current) return;
    const t = setTimeout(async () => {
      if (sending.current) return;
      setSaved("Saving…");
      try { await publishing.saveDraft(inv.id, d); last.current = now; setSaved("Draft saved"); } catch { setSaved("The draft could not be saved. Keep this page open and check your connection."); }
    }, 900);
    return () => clearTimeout(t);
  }, [d, inv.id]);
  const set = (k: keyof ReviewDraft, v: string) => { setSaved("Not saved yet"); setD((x) => ({ ...x, [k]: v })); };
  const enough = !!d.recommendation && !!(d.summary.trim() || d.comments.trim());
  const send = async () => {
    sending.current = true;
    const ok = await run(async () => { await publishing.submitReview(inv.id, d, !anonymous, orcid && !anonymous); reload(); }, "Review sent. Thank you!");
    if (!ok) sending.current = false;
  };
  return (
    <form className="card stack" aria-label="Your review" onSubmit={(e: FormEvent) => e.preventDefault()}>
      <div className="spread"><SectionHeading glyph="write">Your review</SectionHeading><span className="small muted" role="status">{saved}</span></div>
      <p className="muted">Your draft is private. Be kind and concrete: say what you checked and what would change your mind.</p>
      {PARTS.map(([k, label, hint, rows]) => (
        <div className="field" key={k}><label htmlFor={`rv-${k}`}>{label}</label><textarea id={`rv-${k}`} rows={rows} maxLength={20000} value={d[k]} aria-describedby={`rv-${k}-h`} onChange={(e) => set(k, e.target.value)} /><p className="hint" id={`rv-${k}-h`}>{hint}</p></div>
      ))}
      <fieldset className="pub-choices">
        <legend className="pub-label">Overall</legend>
        {(Object.keys(RECOMMENDATION) as Recommendation[]).map((r) => <label key={r} className="check"><input type="radio" name="rec" checked={d.recommendation === r} onChange={() => set("recommendation", r)} /> {RECOMMENDATION[r]}</label>)}
      </fieldset>
      {inv.anonymous ? <p className="notice" role="note">You are anonymous in this review.</p> : <NameChoice anonymous={anonymous} set={setAnonymous} locked={false} />}
      {(anonymous || inv.anonymous) && <AnonymityNote />}
      {inv.orcid_ready && !anonymous && <label className="check"><input type="checkbox" checked={orcid} onChange={(e) => setOrcid(e.target.checked)} /> Add this review to my ORCID record</label>}
      <p className="small muted">The authors see it at once. When the round is closed it becomes public{inv.doi_ready ? " and gets its own DOI" : ""}, and it cannot be changed afterwards.</p>
      <Problem text={error} />
      <div className="row">
        <ConfirmButton label="Send the review" danger={false} className="btn-primary" disabled={busy || !enough} yesLabel="Send it" question={`Send your review ${anonymous ? "anonymously" : "with your name"}? You cannot change it afterwards.`} onConfirm={send} />
        <ConfirmButton label="I can't review it after all" className="btn-ghost" danger={false} question="Step down from this review? Your draft is deleted." yesLabel="Step down" onConfirm={async () => { await run(async () => { await publishing.respond(inv.id, false, false); reload(); }); }} />
      </div>
      {!enough && <p className="small muted">To send it, write a summary or comments and choose an overall view.</p>}
    </form>
  );
}

function Paper({ inv }: { inv: Invitation }) {
  const copy = useApi(() => publishing.reviewCopy(inv.id), [inv.id]);
  return (
    <section className="card stack" aria-label="The paper">
      <Async state={copy} skeleton="post">
        {(c) => (
          <>
            <SectionHeading glyph="read">The paper{c.version ? `, version ${c.version}` : ""}</SectionHeading>
            <Reader content={c.content} format={c.format} label="Paper" />
            <div><ReportContent surface="publishing:manuscript" id={inv.manuscript_id} what="this paper" /></div>
            {c.references.length > 0 && <details><summary>References ({c.references.length})</summary><ol>{c.references.map((r, i) => <li key={i} className="pub-plain">{r}</li>)}</ol></details>}
          </>
        )}
      </Async>
    </section>
  );
}

const OVER: Partial<Record<Invitation["status"], string>> = {
  declined: "You said no to this one. Nothing else is needed.", withdrawn: "A review is no longer needed. Thank you for being ready to help.", expired: "This invitation ran out before you answered. Nothing else is needed.",
};

/** The reviewer's side of one invitation: decide, read and write side by side, then look back and see the answers. */
export function ReviewPage({ inv, reload }: Props) {
  const writing = inv.status === "accepted" && inv.round_open;
  return (
    <div className="stack">
      <p className="muted" style={{ margin: 0 }}>{inv.authors.join(", ")}{inv.round > 1 ? ` · round ${inv.round}` : ""} · {INVITATION[inv.status]}{["invited", "accepted"].includes(inv.status) && inv.due_at ? ` · due ${formatDay(inv.due_at)}` : ""}</p>
      {OVER[inv.status] && <p className="card" role="status">{OVER[inv.status]}</p>}
      {inv.status === "accepted" && !inv.round_open && <p className="card" role="status">This review round ended before you sent your review. Thank you for reading it.</p>}
      {inv.status === "submitted" && <p className="card pub-now" role="status">Your review is with the authors. If they answer you get a message; if they revise the paper you may be asked for another look.</p>}
      {inv.status === "invited" && (
        <>
          <section className="card stack" aria-label="About the paper">
            {inv.why && <><p className="pub-label">Why they asked you</p><p className="pub-plain">{inv.why}</p></>}
            <p className="pub-label">Abstract</p><p className="pub-plain">{inv.abstract || "No abstract."}</p>
            {inv.keywords.length > 0 && <p className="small muted">{inv.keywords.join(", ")}</p>}
            {inv.doi && <p className="small"><Doi doi={inv.doi} isTest={/^10\.(5072|5555)\//.test(inv.doi)} /></p>}
            <div><ReportContent surface="publishing:invitation" id={inv.id} what="this invitation" /></div>
          </section>
          {inv.round_open ? <Answer inv={inv} reload={reload} /> : <p className="card" role="status">This review round is already over.</p>}
        </>
      )}
      {writing && <div className="pub-two"><Paper inv={inv} /><WriteReview inv={inv} reload={reload} /></div>}
      {inv.status === "submitted" && <>{inv.reviews.map((r) => <ReviewCard key={r.id} review={r} headingLevel="h2" />)}<Paper inv={inv} /></>}
    </div>
  );
}
