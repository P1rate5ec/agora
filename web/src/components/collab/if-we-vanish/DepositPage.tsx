"use client";
import { Async, PageHeader } from "@/components/ui";
import { Notices, PreviewTag } from "@/components/FeatureScreen";
import { toast } from "@/components/kit";
import { ifwevanish, type Deposit } from "@/lib/api/ifwevanish";
import { useApi } from "@/lib/useApi";
import { AgentPanel } from "./AgentPanel";
import { Manage } from "./Manage";
import { Problem, useAct } from "./parts";
import { RecipientPanel } from "./RecipientPanel";
import { Report } from "./Report";
import { day, healthWords, historyWords, inDays, plural, STATE, triggerWords } from "./words";
import { ReportContent } from "@/components/ReportContent";

export type Changed = (d: Deposit) => void;

export function DepositPage({ id }: { id: string }) {
  const state = useApi(() => ifwevanish.get(id), [id]);
  return (
    <>
      <PageHeader title={state.data?.title ?? "Deposit"} topBarTitle="Deposit" showTitleOnPhone back={{ href: "/if-we-vanish", label: "If We Vanish" }} actions={<PreviewTag />} />
      <Notices items={["Not legal advice."]} />
      <Async state={state}>{(d) => <View d={d} onChange={(n) => state.setData(n)} />}</Async>
    </>
  );
}

function View({ d, onChange }: { d: Deposit; onChange: Changed }) {
  const ours = d.your_roles.includes("company") || d.your_roles.includes("member");
  const warnings = ours && d.state === "active" ? healthWords(d) : [];
  return (
    <div className="stack">
      <Status d={d} ours={ours} onChange={onChange} />
      {warnings.length > 0 && (
        <section className="alert alert-warning" aria-label="Needs care">
          <ul style={{ margin: 0, paddingLeft: 18 }}>{warnings.map((w) => <li key={w}>{w}</li>)}</ul>
        </section>
      )}
      {d.your_roles.includes("beneficiary") && <RecipientPanel d={d} />}
      {d.your_roles.includes("agent") && <AgentPanel d={d} onChange={onChange} />}
      <Report d={d} onChange={onChange} />
      <People d={d} />
      {d.can.includes("manage") && <Manage d={d} onChange={onChange} />}
      <History d={d} />
      {!ours && <div><ReportContent surface="ifwevanish:deposit" id={d.id} what="this deposit" /></div>}
    </div>
  );
}

/** Where it stands, what happens next, and by when. */
function Status({ d, ours, onChange }: { d: Deposit; ours: boolean; onChange: Changed }) {
  const { busy, err, act } = useAct();
  const breach = d.trigger.kind === "breach";
  async function here() {
    const n = await act(() => ifwevanish.checkIn(d.id));
    if (n) { onChange(n); toast(n.next_due_at ? `Thank you. Next check-in by ${day(n.next_due_at)}.` : "Thank you. We noted it."); }
  }
  return (
    <section className="card stack" aria-label="Status">
      <span className="tag" style={{ alignSelf: "flex-start" }}>{STATE[d.state]}</span>
      {d.state === "active" && d.next_due_at && (
        <div>
          <p className="muted small" style={{ margin: 0 }}>Next check-in</p>
          <p style={{ margin: 0, fontSize: "1.5rem" }}><strong>{day(d.next_due_at)}</strong> <span className="muted">({inDays(d.next_due_at)})</span></p>
          <p className="small muted" style={{ margin: 0 }}>Last check-in {day(d.last_heartbeat_at)}. After a missed one, {plural(d.challenge_days, "day")} remain to answer.</p>
        </div>
      )}
      {d.state === "active" && d.cancel_at && (
        <div className="alert alert-warning" role="note">
          This deposit will be cancelled and its key destroyed on {day(d.cancel_at)}.
          {d.can.includes("manage") && <div><button type="button" className="btn btn-sm" disabled={busy} onClick={() => void act(() => ifwevanish.stopCancel(d.id)).then((n) => n && onChange(n))}>Keep the deposit</button></div>}
        </div>
      )}
      {d.state === "release_pending" && (
        <p style={{ margin: 0 }}><strong>{triggerWords(d)}</strong> {!d.group_id && ours ? "You" : d.depositor_name} can answer until {day(d.challenge_until)} ({inDays(d.challenge_until!)}). After that the release agents are asked.</p>
      )}
      {d.state === "releasable" && (
        <p style={{ margin: 0 }}><strong>{triggerWords(d)}</strong> The waiting period ended on {day(d.challenge_until)}. It opens when {d.k} release agents agree: {d.agents.filter((a) => a.approved).length} did so far.</p>
      )}
      {(d.state === "release_pending" || d.state === "releasable") && d.trigger.kind !== "missed_heartbeat" && d.trigger.evidence && (
        <blockquote style={{ margin: 0, overflowWrap: "anywhere" }}>{d.trigger.evidence}</blockquote>
      )}
      {(d.state === "release_pending" || d.state === "releasable") && d.trigger.answer && <p className="small" style={{ margin: 0, overflowWrap: "anywhere" }}>Answer from {d.depositor_name}: {d.trigger.answer}</p>}
      {d.state === "released" && <p style={{ margin: 0 }}>The release agents agreed on {day(d.released_at)}. The recipients can open it. This cannot be undone.</p>}
      {d.state === "cancelled" && <p style={{ margin: 0 }}>Nothing can be released any more. The key was destroyed.</p>}
      {d.can.includes("check_in") && (
        <div>
          <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void here()}>{busy ? "Sending…" : d.group_id ? "We are still here" : "I am still here"}</button>
          {d.state !== "active" && !breach && <p className="small muted">This stops the release process at once.</p>}
          {d.state !== "active" && breach && <p className="small muted">Checking in shows that you are here, but does not settle a reported breach. Answer it below.</p>}
        </div>
      )}
      {!ours && d.state === "active" && <p className="small muted" style={{ margin: 0 }}>Nothing for you to do as long as {d.depositor_name} checks in.</p>}
      <Problem text={err} />
    </section>
  );
}

function People({ d }: { d: Deposit }) {
  const name = (id: string) => d.names[id] ?? "Member";
  return (
    <section className="card stack" aria-label="People">
      <h2>People</h2>
      <div>
        <h3>Release agents: {d.k} of {d.agents.length} must agree</h3>
        <ul>{d.agents.map((a) => (
          <li key={a.user_id}>{name(a.user_id)} <span className="muted small">{a.approved ? "approved the release" : d.state === "released" ? "was not needed" : d.state === "cancelled" ? "" : !a.ready ? "cannot act at the moment" : a.accepted ? "accepted" : "asked, no answer yet"}</span></li>
        ))}</ul>
        <p className="small muted" style={{ margin: 0 }}>{d.mode === "threshold"
          ? "The key is split between them. Agora stores the locked pieces and cannot open the deposit alone."
          : "Agora holds the key and gives it out only when enough of them agree. Agora could technically open this deposit."}</p>
      </div>
      <div>
        <h3>Receives it</h3>
        {d.beneficiaries.length ? (
          <ul>{d.beneficiaries.map((b) => (
            <li key={b.user_id}>{name(b.user_id)} <span className="muted small">{[b.licence_ref, b.active_until ? `until ${day(b.active_until)}` : "", b.active ? "" : "ended"].filter(Boolean).join(" · ")}</span></li>
          ))}</ul>
        ) : <p className="small muted">Nobody yet.</p>}
      </div>
      {d.arbiter_id && <p style={{ margin: 0 }}>Arbiter: {name(d.arbiter_id)}</p>}
      <details>
        <summary>Fingerprint of version {d.version}</summary>
        <code style={{ overflowWrap: "anywhere" }}>{d.artifact_sha256}</code>
      </details>
    </section>
  );
}

function History({ d }: { d: Deposit }) {
  if (!d.history?.length) return null;
  return (
    <details className="card">
      <summary>History</summary>
      <ul>{[...d.history].reverse().map((h, i) => (
        <li key={i}><span className="muted small">{day(h.at)}</span> {historyWords(h, d.names)}{h.note ? <span className="muted" style={{ overflowWrap: "anywhere" }}>: {h.note}</span> : null}</li>
      ))}</ul>
    </details>
  );
}

