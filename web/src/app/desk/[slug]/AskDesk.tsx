"use client";
import Link from "next/link";
import { useEffect, useState, useSyncExternalStore, type FormEvent } from "react";
import { AnswerText } from "@/components/frontdesk/AnswerText";
import { ConfirmButton } from "@/components/Confirm";
import { ApiError } from "@/lib/api/http";
import { frontdesk, type AskResult } from "@/lib/api/frontdesk";
import { getServerSessionState, getSessionState, subscribeSession } from "@/lib/auth/session";
import { errorText, useAction } from "@/lib/useAction";

/** A question asked from this browser. A visitor has no account, so the token is the only proof that it is theirs;
 * it is kept in this browser (the answer may take days) until they remove the question. */
interface Mine { id: string; token?: string; question: string; result?: AskResult; gone?: boolean }
const key = (slug: string) => `agora.desk.${slug}`;
const KEEP = 20;

function load(slug: string): Mine[] {
  try {
    const v = JSON.parse(localStorage.getItem(key(slug)) ?? "[]") as unknown;
    return Array.isArray(v) ? (v as Mine[]).filter((x) => x && typeof x.id === "string" && typeof x.token === "string") : [];
  } catch {
    return [];  // storage unavailable or not ours
  }
}
/** Only visitors' questions are stored (id, token, their words). A member's are in their account, on Front Desk. */
function store(slug: string, all: Mine[]): void {
  try {
    const keep = all.filter((x) => x.token && !x.gone).slice(0, KEEP).map(({ id, token, question }) => ({ id, token, question }));
    if (keep.length) localStorage.setItem(key(slug), JSON.stringify(keep));
    else localStorage.removeItem(key(slug));
  } catch { /* storage unavailable: the answer still shows while the page is open */ }
}

/** Ask the desk, and find the answers to what was asked before from this browser. */
export function AskDesk({ slug, ai = false, allowVisitors = true, away = false }: { slug: string; ai?: boolean; allowVisitors?: boolean; away?: boolean }) {
  const { session, expired } = useSyncExternalStore(subscribeSession, getSessionState, getServerSessionState);
  const member = Boolean(session) && !expired;
  const [mine, setMine] = useState<Mine[]>([]);
  const [text, setText] = useState("");
  const act = useAction();

  const update = (fn: (all: Mine[]) => Mine[]) => setMine((all) => {
    const next = fn(all);
    store(slug, next);
    return next;
  });
  async function check(m: Mine): Promise<void> {
    try {
      const result = await frontdesk.poll(slug, m.id, m.token);
      update((all) => all.map((x) => (x.id === m.id ? { ...x, result: { ...result, similar: x.result?.similar } } : x)));
    } catch (x) {
      if (x instanceof ApiError && x.status === 404) update((all) => all.map((y) => (y.id === m.id ? { ...y, gone: true } : y)));
      else throw x;
    }
  }
  useEffect(() => {
    const saved = load(slug);
    if (!saved.length) return;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- reading browser storage once on mount
    setMine(saved);
    for (const m of saved) check(m).catch(() => { /* the button below tries again and says why */ });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per desk
  }, [slug]);

  async function ask(e: FormEvent) {
    e.preventDefault();
    const question = text.trim();
    const result = await act.run(() => frontdesk.ask(slug, question, !ai));
    if (!result) return;
    setText("");
    update((all) => [{ id: result.question_id, token: result.asker_token, question, result }, ...all]);
  }

  return (
    <section className="card stack" aria-labelledby="desk-ask">
      <h2 id="desk-ask">Ask a question</h2>
      <p className="small muted">
        {ai ? "An AI answers first, from the abstract and the author's notes, and always says that it is AI. What it cannot answer goes to the author."
          : "The author reads every question. No AI answers here."}
        {away && " The author is away, so an answer may take longer."}
      </p>
      {!allowVisitors && !member ? (
        <p>This desk takes questions from members only. <Link href="/signin">Sign in to ask</Link></p>
      ) : (
        <form className="stack" onSubmit={ask} aria-label="Ask the desk">
          <div className="field">
            <label htmlFor="desk-q">Your question</label>
            <textarea id="desk-q" rows={3} required maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} aria-describedby="desk-q-h" />
            <p id="desk-q-h" className="hint">The author does not see who you are. They may show a question and its answer on this page, so leave out anything private.</p>
          </div>
          <div><button type="submit" className="btn btn-primary" disabled={act.busy || !text.trim()}>{act.busy ? (ai ? "Looking for an answer…" : "Sending…") : "Ask"}</button></div>
        </form>
      )}
      {act.error && <p role="alert" className="alert alert-error">{act.error}</p>}
      <div className="stack" aria-live="polite">
        {mine.map((m) => (
          <MyQuestion key={m.id} m={m} member={member} onCheck={() => check(m)} onRemove={() => update((all) => all.filter((x) => x.id !== m.id))}
            onTakeBack={async () => { await frontdesk.withdraw(slug, m.id, m.token); update((all) => all.filter((x) => x.id !== m.id)); }} />
        ))}
      </div>
    </section>
  );
}

function MyQuestion({ m, member, onCheck, onRemove, onTakeBack }: {
  m: Mine; member: boolean; onCheck: () => Promise<void>; onRemove: () => void; onTakeBack: () => Promise<void>;
}) {
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const r = m.result;
  const waiting = !m.gone && (!r || r.status === "escalated");
  const attempt = async (fn: () => Promise<void>, said?: string) => {
    setBusy(true);
    setNote(null);
    try {
      await fn();
      if (said) setNote(said);
    } catch (x) {
      setNote(errorText(x));
    } finally {
      setBusy(false);
    }
  };
  return (
    <article className="stack fd-mine" aria-label={`Your question: ${m.question}`}>
      <p className="lbl">You asked</p>
      <p className="fd-text"><strong>{m.question}</strong></p>
      {m.gone ? <p>This question is no longer here.</p>
        : r?.answered ? <AnswerText answer={r.answer} label={r.label} by={r.answered_by} citations={r.citations} />
        : <p>{r?.message || "Your question is with the author."}</p>}
      {waiting && (r?.similar?.length ?? 0) > 0 && (
        <div className="stack">
          <p className="small">These answers may already help:</p>
          {r!.similar!.map((s) => <details key={s.id}><summary>{s.question}</summary><AnswerText answer={s.answer} label={s.label} by={s.answered_by} /></details>)}
        </div>
      )}
      {waiting && (m.token
        ? <p className="small muted">Come back to this page in this browser to see the answer. Only this browser knows the question is yours.</p>
        : member && <p className="small muted">We will tell you when it is answered. It is also under <Link href="/front-desk?tab=asked">Front Desk</Link>.</p>)}
      <div className="row">
        {waiting && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void attempt(onCheck, "Checked just now.")}>{busy ? "Checking…" : "Check for an answer"}</button>}
        {waiting && <ConfirmButton label="Take back" question="Delete this question?" yesLabel="Delete" onConfirm={() => attempt(onTakeBack)} />}
        {!waiting && <button type="button" className="btn btn-sm btn-ghost" onClick={onRemove}>Remove from this list</button>}
      </div>
      {note && <p role="status" className="small">{note}</p>}
    </article>
  );
}
