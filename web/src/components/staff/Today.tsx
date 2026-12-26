"use client";
// The staff day on one screen: queues with ages, what is late, what one person cannot finish alone, and which
// safeguards are off. Counts and links only; the queues themselves show the content.
import Link from "next/link";
import { launch, type TodayQueue, type TodaySecond, type TodayView } from "@/lib/api/launch";
import { formatDate } from "@/lib/format";
import { timeAgo } from "@/components/ui";
import { StaffPanel, StaffRow, StaffRows, useStaffList } from "./staffKit";

const SECOND: Record<string, string> = { suspend: "Suspension proposed", ban: "Ban proposed", appeal: "Appeal against your own decision", unsuspend: "Lifting a suspension proposed" };
const OFF: { key: keyof TodayView["safeguards"]; label: string; text: string }[] = [
  { key: "freeze", label: "Fast freeze", text: "One moderator could stop an account for a few hours while a second person decides." },
  { key: "evidence", label: "Evidence copies", text: "Serious content would be kept, encrypted, for the police even if the author deletes it." },
  { key: "pictures", label: "Picture check", text: "Uploaded pictures would be compared with known illegal ones." },
];

export function Today() {
  const q = useStaffList(() => launch.today());
  return (
    <StaffPanel title="Waiting now" state={q} note="A report should be answered within the time you set. Privacy requests have a legal limit of about a month.">
      {(d) => <Day d={d} />}
    </StaffPanel>
  );
}

function Day({ d }: { d: TodayView }) {
  const waiting = d.queues.filter((x) => x.count > 0);
  const work = d.features.filter((x) => x.count > 0);
  const clear = d.queues.length - waiting.length;
  const alone = d.second_person.filter((s) => s.mine).length;
  return (
    <>
      {d.urgent > 0 && (
        <p className="alert alert-error flush" role="alert"><strong>{d.urgent} urgent {d.urgent === 1 ? "report" : "reports"}.</strong> Somebody may be in danger. <Link href="/moderation">Open {d.urgent === 1 ? "it" : "them"} first</Link></p>
      )}
      {!waiting.length && !work.length ? <p className="flush" role="status">Nothing is waiting. You are done for today.</p>
        : <StaffRows label="Queues">{waiting.map((x) => <Queue key={x.key} q={x} />)}{work.map((x) => <Queue key={`${x.module}:${x.label}`} q={x} />)}</StaffRows>}
      {waiting.length > 0 && clear > 0 && <p className="small muted flush">{clear} other {clear === 1 ? "queue is" : "queues are"} empty.</p>}

      <h3 className="gh">Needs a second person</h3>
      {d.second_person.length === 0 ? <p className="small muted flush">Nothing. A suspension, a ban, and an appeal against your own decision always need two people.</p>
        : <StaffRows label="Needs a second person">{d.second_person.map((s) => <Second key={s.report_id ?? s.appeal_id} s={s} />)}</StaffRows>}
      {alone > 0 && d.staff < 2 && (
        <p className="alert alert-warning flush">You are the only staff member, so {alone === 1 ? "this" : "these"} cannot be finished yet. Until a second person joins: remove content and warn, both work alone.</p>
      )}

      {OFF.some((o) => !d.safeguards[o.key]) && (
        <details>
          <summary>Safeguards that are off</summary>
          <ul className="small">{OFF.filter((o) => !d.safeguards[o.key]).map((o) => <li key={o.key}><strong>{o.label}.</strong> {o.text}</li>)}</ul>
          <p className="small muted flush">They stay off until the owner of Agora decides. They are turned on in the server settings, not here.</p>
        </details>
      )}
      <p className="small muted flush">Checked {timeAgo(d.checked_at)}.</p>
    </>
  );
}

function Queue({ q }: { q: Omit<TodayQueue, "key"> }) {
  return (
    <StaffRow label={q.label} title={<>{q.label}</>} tags={<><span className="tag">{q.count}</span>{q.late && <span className="tag tag-accent">Overdue</span>}</>}
      meta={q.oldest_at ? `Oldest: ${timeAgo(q.oldest_at)}` : undefined}
      actions={<Link className="btn btn-sm" href={q.href} aria-label={`Open ${q.label.toLowerCase()}`}>Open</Link>} />
  );
}

function Second({ s }: { s: TodaySecond }) {
  const label = SECOND[s.kind] ?? "Decision proposed";
  return (
    <StaffRow label={label} title={label}
      meta={`${timeAgo(s.since)}${s.expires_at ? ` · lapses ${formatDate(s.expires_at)}` : ""} · ${s.mine ? "you took the first step, so somebody else has to finish it" : "you can finish this"}`}
      actions={<Link className="btn btn-sm" href={s.appeal_id ? "/moderation?tab=appeals" : "/moderation"} aria-label={`Open: ${label.toLowerCase()}`}>Open</Link>} />
  );
}
