"use client";
import { useEffect, useRef, useState } from "react";
import { fieldVerdict, type Choice, type MatchUp, type SkipReason, type Standing } from "@/lib/api/fieldVerdict";
import { ApiError } from "@/lib/api/http";
import { EmptyState } from "@/components/ui";
import { ActionItem, ActionSheet, Chips, ErrorState, Skeleton } from "@/components/kit";
import { fieldName, plural } from "./parts";
import { ReportContent } from "@/components/ReportContent";

const SKIPS: [SkipReason, string][] = [["cannot_judge", "I cannot judge this one"], ["unclear", "The question is unclear"], ["identifies_someone", "It names or gives away a person"]];
type State = { kind: "loading" } | { kind: "pair"; pair: MatchUp } | { kind: "none" } | { kind: "limit" } | { kind: "error"; message: string };

function Pair({ pair, busy, moved, onVote, onSkip }: { pair: MatchUp; busy: boolean; /** A vote brought this pair: move focus to it. */ moved: boolean; onVote: (c: Choice) => void; onSkip: (r: SkipReason) => void }) {
  const [skipping, setSkipping] = useState(false);
  const head = useRef<HTMLHeadingElement>(null);
  useEffect(() => { if (moved) { head.current?.focus({ preventScroll: true }); head.current?.scrollIntoView?.({ block: "center" }); } }, [moved]);
  return (
    <div className="stack">
      <section className="card" aria-labelledby="mu-q">
        <h2 id="mu-q" ref={head} tabIndex={-1} className="ait-label">The question</h2>
        <p className="ait-text"><strong>{pair.question}</strong></p>
      </section>
      <div className="ait-pair">
        <article className="ait-answer" aria-labelledby="mu-a"><h3 id="mu-a">Answer A</h3><p className="ait-text">{pair.answer_a}</p></article>
        <article className="ait-answer" aria-labelledby="mu-b"><h3 id="mu-b">Answer B</h3><p className="ait-text">{pair.answer_b}</p></article>
      </div>
      <p>Which answer would you trust more in your own work?</p>
      <div className="ait-vote" role="group" aria-label="Your vote">
        <button type="button" className="btn btn-primary" disabled={busy} onClick={() => onVote("A")}>A is better</button>
        <button type="button" className="btn" disabled={busy} onClick={() => onVote("tie")}>About equal</button>
        <button type="button" className="btn btn-primary" disabled={busy} onClick={() => onVote("B")}>B is better</button>
      </div>
      <div><button type="button" className="btn btn-sm btn-ghost" disabled={busy} onClick={() => setSkipping(true)}>Skip or report</button></div>
      <div><ReportContent surface="fieldverdict:question" id={pair.question_id} what="this question and its answers" /></div>
      <ActionSheet open={skipping} onClose={() => setSkipping(false)} title="Why skip it?">
        {SKIPS.map(([r, label]) => <ActionItem key={r} onClick={() => { setSkipping(false); onSkip(r); }}>{label}</ActionItem>)}
      </ActionSheet>
    </div>
  );
}

export function Judge({ me, onChange, toQuestions }: { me: Standing; onChange: () => void; toQuestions: () => void }) {
  const [field, setField] = useState(() => [...me.fields].sort((a, b) => b.live_questions - a.live_questions)[0]?.field ?? "");
  const [state, setState] = useState<State>({ kind: "loading" });
  const [turn, setTurn] = useState(0);
  const [left, setLeft] = useState(me.left_today);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (!field) return;
    let live = true;
    fieldVerdict.matchUp(field).then((pair) => live && setState({ kind: "pair", pair })).catch((x: unknown) => {
      if (!live) return;
      const s = x instanceof ApiError ? x.status : 0;
      setState(s === 404 ? { kind: "none" } : s === 429 ? { kind: "limit" } : { kind: "error", message: x instanceof Error ? x.message : "Could not load the next pair." });
    });
    return () => { live = false; };
  }, [field, turn]);
  const next = () => { setState({ kind: "loading" }); setTurn((t) => t + 1); };

  async function send(work: () => Promise<{ left_today: number }>, said: string) {
    setBusy(true);
    setErr(null);
    try {
      setLeft((await work()).left_today);
      setNote(said);
      onChange();
      next();
    } catch (x) {
      if (x instanceof ApiError && x.status === 409) { setNote("That pair was withdrawn. Here is another."); next(); }  // question ended, or already answered in another tab
      else setErr(x instanceof Error ? x.message : "Your vote was not saved. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  if (!me.fields.length) {
    return <EmptyState k="study" title="Judging is for practitioners" text="Your fields come from papers of yours that Agora could confirm. Connect your research record, and the fields you publish in appear here. The rankings are open to everyone."
      actions={[{ label: "Add your papers", href: "/settings/papers" }]} />;
  }
  return (
    <div className="stack">
      {me.fields.length > 1 && <Chips label="Field" value={field} onChange={(f) => { setField(f); setNote(""); setErr(null); setState({ kind: "loading" }); }} items={me.fields.map((f) => ({ id: f.field, label: fieldName(f.field) }))} />}
      <div className="spread small muted"><span role="status">{note}</span><span>{plural(left, "vote")} left today</span></div>
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      {state.kind === "loading" && <Skeleton variant="card" count={2} />}
      {state.kind === "pair" && (
        <Pair key={state.pair.matchup_id} pair={state.pair} busy={busy} moved={turn > 0} onVote={(c) => void send(() => fieldVerdict.vote(state.pair.matchup_id, c), "Vote saved. Thank you.")}
          onSkip={(r) => void send(() => fieldVerdict.skip(state.pair.matchup_id, r), r === "cannot_judge" ? "Skipped." : "Thank you. If another judge agrees, the question is paused.")} />
      )}
      {state.kind === "none" && <EmptyState k="done" title="Nothing left to judge here" text={`You have seen every pair in ${fieldName(field)}, or no answers are in yet. New pairs appear as members add questions.`} actions={[{ label: "Add a question", onClick: toQuestions }]} />}
      {state.kind === "limit" && <EmptyState k="wait" title="Enough for today" text="A tired judge is a worse judge. Come back tomorrow." />}
      {state.kind === "error" && <ErrorState message={state.message} onRetry={next} />}
      <p className="small muted">You never learn which models you compared, and nobody sees how you voted. You also never judge a maker you work with: tell us under Conflicts.</p>
    </div>
  );
}
