"use client";
// Small shared pieces of the Questions forum: vote arrows, plain-text bodies, author line, community links, report form.
import Link from "next/link";
import { useState, type FormEvent, type ReactNode } from "react";
import { communityLabel, REPORT_REASONS, type Author, type Community, type Vote } from "@/lib/api/questions";
import { timeAgo } from "@/components/ui";

/** Reddit-style up/down arrows with the net score. Optimistic: the score moves at once, and snaps back if the call
 * fails. `disabled` (own posts, closed threads) still shows the score. */
export function VoteArrows({ score, myVote, disabled, onVote, label, horizontal }: {
  score: number; myVote: Vote; disabled?: boolean; label: string; horizontal?: boolean;
  onVote: (v: Vote) => Promise<{ score: number; my_vote: Vote }>;
}) {
  const [state, setState] = useState({ score, myVote });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function cast(v: Vote) {
    const next: Vote = state.myVote === v ? 0 : v;
    const before = state;
    setState({ score: state.score - state.myVote + next, myVote: next });
    setBusy(true);
    setErr(null);
    try {
      const r = await onVote(next);
      setState({ score: r.score, myVote: r.my_vote });
    } catch (e) {
      setState(before);
      setErr(e instanceof Error ? e.message : "Your vote did not count. Try again.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className={`q-votes${horizontal ? " q-votes-h" : ""}`} role="group" aria-label={`Vote on ${label}`}>
      <button type="button" className="q-arrow q-up" aria-label="Upvote" aria-pressed={state.myVote === 1}
        disabled={disabled || busy} onClick={() => cast(1)}>▲</button>
      <span className="q-score" aria-label={`Score ${state.score}`}>{state.score}</span>
      <button type="button" className="q-arrow q-down" aria-label="Downvote" aria-pressed={state.myVote === -1}
        disabled={disabled || busy} onClick={() => cast(-1)}>▼</button>
      {err && <span role="alert" className="sr-only">{err}</span>}
    </div>
  );
}

const FENCE = /```[^\n]*\n?([\s\S]*?)```/g;

/** Plain text with line breaks kept; ```fenced``` parts shown as code. Never HTML: React escapes everything. */
export function Body({ text, className = "q-body" }: { text: string; className?: string }) {
  const parts: ReactNode[] = [];
  let last = 0;
  let i = 0;
  for (const m of text.matchAll(FENCE)) {
    if (m.index! > last) parts.push(<span key={i++}>{text.slice(last, m.index)}</span>);
    parts.push(<pre key={i++} className="q-code"><code>{m[1]}</code></pre>);
    last = m.index! + m[0].length;
  }
  if (last < text.length) parts.push(<span key={i++}>{text.slice(last)}</span>);
  return <div className={className}>{parts}</div>;
}

export function AuthorLine({ author, at, edited, children }: { author: Author | null; at: string; edited?: string | null; children?: ReactNode }) {
  const name = author ? author.display_name || "Member" : "[deleted]";
  return (
    <span className="q-meta small">
      {author?.user_id && !author.anonymous && !author.mine ? (
        <Link href={`/profile/${encodeURIComponent(author.user_id)}`} className="q-author">{name}</Link>
      ) : (
        <span className={`q-author${author?.anonymous ? " q-anon" : ""}`}>{author?.mine ? `${name} (you)` : name}</span>
      )}
      {author?.flair?.label && !author.anonymous && <span className="tag q-flair" title="Rank on Agora">{author.flair.label}</span>}
      {author?.mine && author.anonymous && <span className="tag" title="Only you see that this is yours">anonymous</span>}
      <span aria-hidden="true">·</span>
      <time dateTime={at} title={new Date(at).toLocaleString()}>{timeAgo(at)}</time>
      {edited && <span className="muted" title={`Edited ${new Date(edited).toLocaleString()}`}>· edited</span>}
      {children}
    </span>
  );
}

export function CommunityLinks({ items }: { items: Community[] }) {
  if (!items.length) return null;
  return (
    <span className="q-communities">
      {items.map((c) => (
        <Link key={c.slug} href={`/questions?c=${encodeURIComponent(c.slug)}`} className="q-community">{communityLabel(c.slug)}</Link>
      ))}
    </span>
  );
}

/** Research fields a question is tagged with (they also fill members' Home when on their profile). */
export function FieldLinks({ fields }: { fields: string[] }) {
  if (!fields.length) return null;
  return (
    <span className="q-fields">
      {fields.map((f) => {
        const slug = f.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
        return <Link key={f} href={`/questions?field=${encodeURIComponent(slug)}`} className="q-field">{f}</Link>;
      })}
    </span>
  );
}

/** Report to the moderators. The server binds the real author (also for anonymous posts); the author is not told. */
export function ReportForm({ onSend, onDone }: { onSend: (reason: string, details: string) => Promise<unknown>; onDone: (msg: string) => void }) {
  const [reason, setReason] = useState<string>(REPORT_REASONS[0].id);
  const [details, setDetails] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      await onSend(reason, details.trim());
      onDone("Reported. Moderators will look at it; the author is not told who reported.");
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : "The report did not go through. Try again.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="card stack q-report" onSubmit={submit} aria-label="Report">
      <div className="field">
        <label>Reason
          <select value={reason} onChange={(e) => setReason(e.target.value)}>
            {REPORT_REASONS.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
          </select>
        </label>
      </div>
      <div className="field">
        <label>Details (optional)
          <textarea maxLength={2000} value={details} onChange={(e) => setDetails(e.target.value)} />
        </label>
      </div>
      <div className="row">
        <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>Send report</button>
      </div>
      {err && <p role="alert" className="alert alert-error small">{err}</p>}
    </form>
  );
}

export function errText(e: unknown, fallback: string): string {
  return e instanceof Error && e.message ? e.message : fallback;
}
