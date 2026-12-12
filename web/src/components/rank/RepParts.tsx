"use client";
// Pieces of the "Your reputation" page: the rank hero with an animated progress bar, the Radiants breakdown tiles,
// the recent-activity list, the awards grid and the cosmic ladder. Calm on purpose: no streaks, no leaderboard, no
// comparison with other members.
import { useEffect, useRef, useState } from "react";
import { reputation, sourceLabel, type Award, type Credit, type MyReputation } from "@/lib/api/reputation";
import { useApi } from "@/lib/useApi";
import { StatusTag, timeAgo } from "@/components/ui";
import { EmptyState, pop, toast } from "@/components/kit";
import { Glyph } from "@/components/Glyph";
import { CosmicBadge, LEVELS, TIERS } from "./CosmicBadge";

/** Fills from 0 to `pct` once after mount (a CSS transition, dropped under reduced motion). */
function ProgressBar({ pct, label }: { pct: number; label: string }) {
  const [shown, setShown] = useState(0);
  useEffect(() => {
    const id = requestAnimationFrame(() => setShown(pct));
    return () => cancelAnimationFrame(id);
  }, [pct]);
  return (
    <div className="rep-bar" role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct}>
      <span className="rep-bar-fill" style={{ transform: `scaleX(${shown / 100})` }} />
    </div>
  );
}

export function RankHero({ d }: { d: MyReputation }) {
  const r = d.rank;
  const pct = Math.max(0, Math.min(100, Math.round(r.progress * 100)));
  return (
    <section className="rep-hero" aria-labelledby="rank-h">
      <div className="rep-hero-badge"><CosmicBadge step={r.step} size={112} label="" /></div>
      <div className="rep-hero-text">
        <p className="rep-kicker">Your rank · step {r.step} of {r.steps}</p>
        <h2 id="rank-h" className="rep-rank">{r.name}</h2>
        <p className="rep-total"><strong>{r.radiants.toLocaleString()}</strong> Radiants
          {r.parsecs > 0 && <span className="muted"> · {r.parsecs} {r.parsecs === 1 ? "parsec" : "parsecs"}</span>}</p>
      </div>
      <div className="rep-progress">
        {r.next_at !== null ? (
          <>
            <ProgressBar pct={pct} label={`Progress to ${r.next_name}`} />
            <p className="small rep-next"><span>{(r.next_at - r.radiants).toLocaleString()} Radiants to <strong>{r.next_name}</strong></span>
              <span className="muted" aria-hidden="true">{pct}%</span></p>
          </>
        ) : <p className="small">The top of the ladder. Finn salutes you.</p>}
      </div>
      <p className="small muted rep-plain">
        {d.chronons > 0 ? `Active in ${d.chronons} ${d.chronons === 1 ? "month" : "months"}. ` : ""}
        Radiants come from upvotes and awards other members give you. Downvotes can lower them, but your badge keeps the
        highest step you reached.
      </p>
      {d.vectors.length > 0 && (
        <p className="small muted rep-plain">Fields you helped: {d.vectors.map((v) => `${v.field} ${Math.round(v.share * 100)}%`).join(", ")}</p>
      )}
      {d.settings.under_review && <StatusTag status="under_review" label="Under review: hidden from others for now" />}
      {d.proposal && <p className="small muted rep-plain">The ladder numbers are still a proposal and may change.</p>}
    </section>
  );
}

/** Like Reddit's karma breakdown on a profile, as quiet tiles. */
export function Breakdown({ b }: { b: NonNullable<MyReputation["radiants"]> }) {
  const rows: [string, number, string][] = [
    ["Post Radiants", b.post, "Upvotes minus downvotes on your questions and Home posts"],
    ["Comment Radiants", b.comment, "Upvotes minus downvotes on your answers, replies and Home replies"],
    ["Awards received", b.awardee, "Awards other members and group staff gave you"],
    ["Awards given", b.awarder, "A thank-you for recognising others"],
    ["Confirmed help", b.help, "Help someone else confirmed, like an accepted assist"],
  ];
  return (
    <section aria-labelledby="rad-h" className="rep-sec">
      <h2 id="rad-h" className="gh"><Glyph k="point" />Where your Radiants come from</h2>
      <dl className="rep-tiles">
        {rows.map(([label, n, help]) => (
          <div key={label} className="rep-tile">
            <dt>{label}</dt>
            <dd><strong className="rep-num">{n.toLocaleString()}</strong><span className="small muted rep-help">{help}</span></dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

export function Recent({ items }: { items: Credit[] }) {
  return (
    <section className="rep-sec" aria-labelledby="recent-h">
      <h2 id="recent-h" className="gh"><Glyph k="ledger" />Help and awards</h2>
      <p className="small muted rep-plain">Votes are counted live in the totals above; this list shows confirmed help and awards.</p>
      {items.length === 0 ? (
        <EmptyState compact glyph="help" title="Nothing here yet" text="Help someone and have it accepted, or receive an award."
          actions={[{ label: "Answer a question", href: "/questions?sort=unanswered" }]} />
      ) : (
        <ul className="plain rep-list">
          {items.map((c) => (
            <li key={c.id} className="rep-row">
              <span className="rep-row-main">
                <span>{sourceLabel(c.source_event)}</span>
                {c.reversal && <StatusTag status="reversed" />}
                {!c.reversal && c.amount < c.requested && <span className="small muted">limit reached: {c.requested - c.amount} not counted</span>}
              </span>
              <span className="rep-row-side">
                <strong className={c.amount > 0 ? "rep-plus" : "rep-minus"}>{c.amount > 0 ? `+${c.amount}` : c.amount}</strong>
                <span className="small muted">{timeAgo(c.created_at)}</span>
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function Awards({ awards, left, onChange }: { awards: Award[]; left: number; onChange: (a: Award) => void }) {
  return (
    <section className="rep-sec" aria-labelledby="awards-h">
      <h2 id="awards-h" className="gh"><Glyph k="seal" />Awards</h2>
      <p className="small muted rep-plain">You have {left} of 3 peer awards left to give this week. You choose which awards show on your profile.</p>
      {awards.length === 0 ? <EmptyState compact glyph="seal" title="No awards yet" text="Members and group staff can give you one for help that mattered." /> : (
        <ul className="plain rep-awards">{awards.map((a) => <AwardTile key={a.id} a={a} onChange={onChange} />)}</ul>
      )}
    </section>
  );
}

/** Show / hide on profile, optimistic with rollback. */
function AwardTile({ a, onChange }: { a: Award; onChange: (a: Award) => void }) {
  const [busy, setBusy] = useState(false);
  const ref = useRef<HTMLLIElement>(null);
  async function toggle() {
    setBusy(true);
    const before = a;
    onChange({ ...a, visible: !a.visible });
    try {
      onChange(await reputation.setAwardVisible(a.id, !a.visible));
      if (!a.visible) pop(ref.current);
    } catch {
      onChange(before);
      toast({ message: "That did not save. Try again.", tone: "error" });
    } finally {
      setBusy(false);
    }
  }
  return (
    <li ref={ref} className={`rep-award${a.visible ? "" : " is-hidden"}`}>
      <Glyph k="seal" size="lg" className="rep-award-glyph" />
      <strong className="rep-award-name">{a.name}</strong>
      {a.note && <span className="small rep-award-note">{a.note}</span>}
      <span className="small muted">{timeAgo(a.created_at)}{a.visible ? " · on your profile" : " · hidden"}</span>
      <button className="btn btn-sm btn-ghost" disabled={busy} onClick={() => void toggle()}>
        {a.visible ? "Hide from profile" : "Show on profile"}<span className="sr-only">: {a.name}</span>
      </button>
    </li>
  );
}

/** All 25 steps: moon, planet, star, nebula, galaxy, each with 0-4 orbit rings. */
export function Ladder({ step }: { step: number }) {
  const lad = useApi(() => reputation.ladder());
  return (
    <section className="rep-sec" aria-labelledby="ladder-h">
      <h2 id="ladder-h" className="gh"><Glyph k="honor" />The cosmic ladder</h2>
      <p className="small muted rep-plain">Each tier is a bigger thing in space. Each level adds an orbit ring.
        Radiants can go down with downvotes, like karma, but your badge keeps the highest step you reached.</p>
      <div className="ladder rep-ladder" role="list">
        {TIERS.map((tier, t) => (
          <div key={tier} className={`ladder-row${Math.floor((step - 1) / 5) === t ? " is-tier" : ""}`} role="listitem" aria-label={tier}>
            <span className="ladder-tier">{tier}</span>
            {LEVELS.map((level, l) => {
              const n = t * 5 + l + 1;
              const need = lad.data?.steps[n - 1]?.radiants;
              return (
                <span key={level} className={`ladder-step${n === step ? " is-here" : ""}${n > step ? " is-ahead" : ""}${n < step ? " is-done" : ""}`}
                  aria-current={n === step ? "step" : undefined}>
                  <CosmicBadge step={n} size={40} label={`${tier} · ${level}`} />
                  <span className="small">{level}</span>
                  {need !== undefined && <span className="small muted">{need.toLocaleString()}</span>}
                </span>
              );
            })}
          </div>
        ))}
      </div>
    </section>
  );
}
