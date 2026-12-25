"use client";
// Small shared pieces of the Questions forum: the vote pill, plain-text bodies, author line, community links, report form.
import { formatAbsolute } from "@/lib/format";
import Link from "next/link";
import { useRef, useState, type FormEvent, type ReactNode } from "react";
import { communityLabel, REPORT_REASONS, type Author, type Community, type Vote } from "@/lib/api/questions";
import { timeAgo } from "@/components/ui";
import { CodeBlock, InlineCode, splitFences } from "@/components/CodeBlock";
import { LinkedText } from "@/components/LinkedText";
import { Avatar, IconButton, pop, toast } from "@/components/kit";
import { Glyph } from "@/components/Glyph";

const Up = <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><path d="M8 3 L14 11 H2 Z" fill="currentColor" /></svg>;
const Down = <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><path d="M8 13 L2 5 H14 Z" fill="currentColor" /></svg>;

/** Up / score / down. Optimistic: the score moves at once and pops; if the call fails it snaps back and a toast says
 * so. `disabled` (own posts, closed threads) still shows the score. `vertical` for the list's vote column. */
export function VotePill({ score, myVote, disabled, onVote, label, vertical }: {
  score: number; myVote: Vote; disabled?: boolean; label: string; vertical?: boolean;
  onVote: (v: Vote) => Promise<{ score: number; my_vote: Vote }>;
}) {
  const [state, setState] = useState({ score, myVote });
  const [busy, setBusy] = useState(false);
  const num = useRef<HTMLSpanElement>(null);
  async function cast(v: Vote) {
    const next: Vote = state.myVote === v ? 0 : v;
    const before = state;
    setState({ score: state.score - state.myVote + next, myVote: next });
    if (next !== 0) pop(num.current);
    setBusy(true);
    try {
      const r = await onVote(next);
      setState({ score: r.score, myVote: r.my_vote });
    } catch (e) {
      setState(before);
      toast({ message: errText(e, "Your vote did not count. Try again."), tone: "error" });
    } finally {
      setBusy(false);
    }
  }
  const tone = state.myVote === 1 ? " is-up" : state.myVote === -1 ? " is-down" : "";
  return (
    <div className={`q-vote${vertical ? " q-vote-v" : ""}${tone}`} role="group" aria-label={`Vote on ${label}`}>
      <IconButton label="Upvote" icon={Up} pressed={state.myVote === 1} disabled={disabled || busy} className="q-vote-btn q-up" onClick={() => cast(1)} />
      <span ref={num} className="q-score" aria-label={`Score ${state.score}`}>{compact(state.score)}</span>
      <IconButton label="Downvote" icon={Down} pressed={state.myVote === -1} disabled={disabled || busy} className="q-vote-btn q-down" onClick={() => cast(-1)} />
    </div>
  );
}

/** 1234 -> 1.2k, so the pill keeps its width. */
export const compact = (n: number) => (Math.abs(n) >= 10_000 ? `${Math.round(n / 1000)}k` : Math.abs(n) >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n));

/** Plain text with line breaks kept; ```fenced``` parts as highlighted code blocks, `inline` as code. Never HTML. */
export function Body({ text, className = "q-body" }: { text: string; className?: string }) {
  return (
    <div className={className}>
      {splitFences(text).map((p, i) => p.kind === "block"
        ? <CodeBlock key={i} code={p.code} language={p.lang} />
        // the newline right after a closing fence (or before an opening one) is layout, not content
        : <TextPart key={i} text={p.text.replace(/^\n/, "").replace(/\n$/, "")} />)}
    </div>
  );
}

function TextPart({ text }: { text: string }) {
  if (!text.trim()) return null;
  return (
    <p className="q-p">
      {text.split(/(`[^`\n]+`)/g).map((seg, i) => (seg.length > 2 && seg.startsWith("`") && seg.endsWith("`")
        ? <InlineCode key={i}>{seg.slice(1, -1)}</InlineCode> : <LinkedText key={i} text={seg} />))}
    </p>
  );
}

/** Who wrote it and when. Anonymous posts get a masked mark and the server's display text only: no id, link, avatar
 * or flair is ever rendered for them, and no "yours" mark either (not even your own, so a glance at your screen does
 * not give you away; edit and delete stay in the post's More menu, which uses `mine`). */
export function AuthorLine({ author, at, edited, children, avatar = true }: {
  author: Author | null; at: string; edited?: string | null; children?: ReactNode; avatar?: boolean;
}) {
  const anon = !!author?.anonymous;
  const name = author ? author.display_name || "Member" : "[deleted]";
  const linkable = !!author?.user_id && !anon && !author.mine;
  return (
    <span className="q-meta small">
      {avatar && (anon ? <span className="q-anon-mark" aria-hidden="true"><Glyph k="conceal" size="sm" /></span>
        : author ? <Avatar name={name} userId={linkable || author.mine ? author.user_id : null} size="xs" />
          : <span className="q-anon-mark is-gone" aria-hidden="true" />)}
      {linkable ? (
        <Link href={`/profile/${encodeURIComponent(author!.user_id!)}`} className="q-author">{name}</Link>
      ) : (
        <span className={`q-author${anon ? " q-anon" : ""}`}>{author?.mine && !anon ? `${name} (you)` : name}</span>
      )}
      {author?.flair?.label && !anon && <span className="q-flair" title="Rank on Agora">{author.flair.label}</span>}
      <span aria-hidden="true" className="q-dot">·</span>
      <time dateTime={at} title={formatAbsolute(at)}>{timeAgo(at)}</time>
      {edited && <span className="q-edited" title={`Edited ${formatAbsolute(edited)}`}>· edited</span>}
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

/** Answered / open / closed / removed, as one quiet badge. */
export function StatusBadge({ answered, status }: { answered: boolean; status: string }) {
  if (status === "removed") return <span className="q-badge is-removed">Removed</span>;
  if (answered) return <span className="q-badge is-solved"><span aria-hidden="true">✓ </span>Solved</span>;
  if (status === "closed") return <span className="q-badge is-closed">Closed</span>;
  return null;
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
    <form className="stack q-report" onSubmit={submit} aria-label="Report">
      <fieldset className="q-reasons">
        <legend className="q-label">Reason</legend>
        {REPORT_REASONS.map((r) => (
          <label key={r.id} className="q-radio press">
            <input type="radio" name="q-report-reason" value={r.id} checked={reason === r.id} onChange={() => setReason(r.id)} /> {r.label}
          </label>
        ))}
      </fieldset>
      <label className="field">Details (optional)
        <textarea maxLength={2000} rows={3} value={details} onChange={(e) => setDetails(e.target.value)} />
      </label>
      <p className="small muted">The author is not told who reported.</p>
      <button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Sending…" : "Send report"}</button>
      {err && <p role="alert" className="alert alert-error small">{err}</p>}
    </form>
  );
}

export function errText(e: unknown, fallback: string): string {
  return e instanceof Error && e.message ? e.message : fallback;
}
