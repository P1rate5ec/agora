"use client";
import { useState } from "react";
import { reputation, sourceLabel, type Award, type MyReputation } from "@/lib/api/reputation";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState, PageHeader, StatusTag, timeAgo } from "@/components/ui";
import { Glyph } from "@/components/Glyph";
import { ReputationSettingsSection } from "@/components/Reputation";
import { CosmicBadge, LEVELS, TIERS } from "@/components/rank/CosmicBadge";

export default function ReputationPage() {
  const me = useApi(() => reputation.me());
  return (
    <>
      <PageHeader title="Your reputation"
        subtitle="Radiants work like karma on Reddit: they come from other members' upvotes and awards. Nothing here is for sale, and there are no streaks." />
      <Async state={me}>{(d) => <Body d={d} onAward={(a) => me.setData({ ...d, awards: d.awards.map((x) => (x.id === a.id ? a : x)) })} />}</Async>
    </>
  );
}

function Body({ d, onAward }: { d: MyReputation; onAward: (a: Award) => void }) {
  const r = d.rank;
  const pct = Math.round(r.progress * 100);
  return (
    <div className="stack">
      <section className="card stack" aria-labelledby="rank-h">
        <div className="row" style={{ alignItems: "center", gap: 16, flexWrap: "nowrap" }}>
          <CosmicBadge step={r.step} size={88} label="" />
          <div className="stack" style={{ gap: 4 }}>
            <h2 id="rank-h" style={{ margin: 0 }}>{r.name}</h2>
            <p className="small muted" style={{ margin: 0 }}>
              Step {r.step} of {r.steps} · {r.radiants.toLocaleString()} Radiants{r.parsecs > 0 ? ` · ${r.parsecs} ${r.parsecs === 1 ? "parsec" : "parsecs"}` : ""}
              {d.chronons > 0 ? ` · active in ${d.chronons} ${d.chronons === 1 ? "month" : "months"}` : ""}
            </p>
          </div>
        </div>
        {d.radiants && <Breakdown b={d.radiants} />}
        {r.next_at !== null ? (
          <>
            <progress value={pct} max={100} aria-label={`Progress to ${r.next_name}`} style={{ width: "100%" }} />
            <p className="small" style={{ margin: 0 }}>{(r.next_at - r.radiants).toLocaleString()} Radiants to {r.next_name}</p>
          </>
        ) : <p className="small" style={{ margin: 0 }}>The top of the ladder. Finn salutes you.</p>}
        {d.vectors.length > 0 && (
          <p className="small muted" style={{ margin: 0 }}>
            Fields you helped: {d.vectors.map((v) => `${v.field} ${Math.round(v.share * 100)}%`).join(", ")}
          </p>
        )}
        {d.settings.under_review && <StatusTag status="under_review" label="Under review: hidden from others for now" />}
        {d.proposal && <p className="small muted" style={{ margin: 0 }}>The ladder numbers are still a proposal and may change.</p>}
      </section>

      <Ladder step={r.step} />

      <section className="card stack" aria-labelledby="recent-h">
        <h2 id="recent-h" className="gh"><Glyph k="ledger" />Help and awards</h2>
        <p className="small muted" style={{ margin: 0 }}>Votes are counted live in the totals above; this list shows confirmed help and awards.</p>
        {d.recent.length === 0 ? <EmptyState text="Nothing here yet. Help someone and have it accepted, or receive an award." /> : (
          <ul className="stack plain">
            {d.recent.map((c) => (
              <li key={c.id} className="spread">
                <span>
                  {sourceLabel(c.source_event)}
                  {c.reversal && <> <StatusTag status="reversed" /></>}
                  {!c.reversal && c.amount < c.requested && <span className="small muted"> (limit reached: {c.requested - c.amount} not counted)</span>}
                </span>
                <span className="row">
                  <strong>{c.amount > 0 ? `+${c.amount}` : c.amount}</strong>
                  <span className="small muted">{timeAgo(c.created_at)}</span>
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="card stack" aria-labelledby="awards-h">
        <h2 id="awards-h" className="gh"><Glyph k="seal" />Awards</h2>
        <p className="small muted" style={{ margin: 0 }}>You have {d.peer_awards_left} of 3 peer awards left to give this week.</p>
        {d.awards.length === 0 ? <EmptyState text="No awards yet." /> : (
          <ul className="stack plain">{d.awards.map((a) => <AwardRow key={a.id} a={a} onChange={onAward} />)}</ul>
        )}
      </section>

      <ReputationSettingsSection me={d.user_id} />
    </div>
  );
}

function AwardRow({ a, onChange }: { a: Award; onChange: (a: Award) => void }) {
  const [busy, setBusy] = useState(false);
  async function toggle() {
    setBusy(true);
    try {
      onChange(await reputation.setAwardVisible(a.id, !a.visible));
    } finally {
      setBusy(false);
    }
  }
  return (
    <li className="spread">
      <span className="row">
        <span className="tag">{a.name}</span>
        {a.note && <span className="small">{a.note}</span>}
        <span className="small muted">{timeAgo(a.created_at)}</span>
      </span>
      <button className="btn btn-sm btn-ghost" disabled={busy} onClick={() => void toggle()}>
        {a.visible ? "Hide from profile" : "Show on profile"}<span className="sr-only">: {a.name}</span>
      </button>
    </li>
  );
}

/** Like Reddit's karma breakdown on a profile. */
function Breakdown({ b }: { b: NonNullable<MyReputation["radiants"]> }) {
  const rows: [string, number, string][] = [
    ["Post Radiants", b.post, "Upvotes minus downvotes on your questions and Home posts"],
    ["Comment Radiants", b.comment, "Upvotes minus downvotes on your answers, replies and Home replies"],
    ["Awards received", b.awardee, "Awards other members and group staff gave you"],
    ["Awards given", b.awarder, "A thank-you for recognising others"],
    ["Confirmed help", b.help, "Help someone else confirmed, like an accepted assist"],
  ];
  return (
    <dl className="kv rad-grid">
      {rows.map(([label, n, help]) => (
        <div key={label}>
          <dt title={help}>{label}</dt>
          <dd><strong>{n.toLocaleString()}</strong><span className="small muted"> {help}</span></dd>
        </div>
      ))}
    </dl>
  );
}

/** All 25 steps: moon, planet, star, nebula, galaxy, each with 0-4 orbit rings. */
function Ladder({ step }: { step: number }) {
  const lad = useApi(() => reputation.ladder());
  return (
    <section className="card stack" aria-labelledby="ladder-h">
      <h2 id="ladder-h" className="gh"><Glyph k="star" />The cosmic ladder</h2>
      <p className="small muted" style={{ margin: 0 }}>Each tier is a bigger thing in space. Each level adds an orbit ring.
        Radiants can go down with downvotes, like karma, but your badge keeps the highest step you reached.</p>
      <div className="ladder" role="list">
        {TIERS.map((tier, t) => (
          <div key={tier} className="ladder-row" role="listitem" aria-label={tier}>
            <span className="ladder-tier">{tier}</span>
            {LEVELS.map((level, l) => {
              const n = t * 5 + l + 1;
              const need = lad.data?.steps[n - 1]?.radiants;
              return (
                <span key={level} className={`ladder-step${n === step ? " is-here" : ""}${n > step ? " is-ahead" : ""}`}
                  aria-current={n === step ? "step" : undefined}>
                  <CosmicBadge step={n} size={44} label={`${tier} · ${level}`} />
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
