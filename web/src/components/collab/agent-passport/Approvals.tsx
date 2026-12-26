"use client";
import Link from "next/link";
import { money, passport, type ApprovalState, type SpendApproval } from "@/lib/api/passport";
import { formatAbsolute, formatDate } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { SectionHeading, toast } from "@/components/kit";
import { Problem, useAction } from "./parts";
import { usePages } from "./usePages";

const STATES: Record<ApprovalState, string> = { waiting: "Waiting for you", approved: "Approved, not used yet", used: "Approved and used", declined: "You said no",
  expired: "Ran out", agent_stopped: "Agent stopped" };

export function why(reason: string | null): string {
  const r = (reason ?? "").replace(/: a human must approve$/, "");
  const known: Record<string, string> = { "no active allowance": "It has no allowance.", "purpose not allowed": "Your allowance does not cover this kind of payment.",
    "counterparty not allowed": "This person is not on your list of people it may pay.", "above the per-transaction limit": "It is above your limit for one payment.",
    "above the daily limit": "It would go over your limit for the day.", "above the monthly limit": "It would go over your limit for the month." };
  if (/^the allowance is in /.test(r)) return "It is in another currency than your allowance.";
  return known[r] ?? "It is outside your allowance.";
}

const What = ({ a, past }: { a: SpendApproval; past?: boolean }) => (
  <><strong>{a.agent_name}</strong> {past ? "asked" : "wants"} to spend <strong>{money(a.amount_minor, a.currency)}</strong>{a.to_name ? <> with <strong>{a.to_name}</strong></> : ""}</>
);

/** Payments outside the allowance: the owner's yes or no, and what happened to earlier ones. */
export function Approvals({ onChanged }: { onChanged: () => void }) {
  const waiting = useApi(() => passport.waiting(), []);
  const past = usePages((offset) => passport.approvals(offset), "all");
  const act = useAction();
  async function decide(fn: () => Promise<unknown>, done: string) {
    if (await act.run(fn)) toast(done);
    waiting.reload();  // also after an error: it may have been decided or run out elsewhere
    past.reload();
    onChanged();
  }
  const old = past.rows.filter((a) => a.state !== "waiting");
  return (
    <div className="stack">
      <Problem text={act.error} />
      <section className="card stack" aria-labelledby="ap-wait">
        <SectionHeading id="ap-wait" glyph="wait">Waiting for you</SectionHeading>
        <Async state={waiting} skeleton="row">
          {(rows) => !rows.length ? <EmptyState compact k="done" title="Nothing is waiting" text="When an agent wants to spend outside its allowance, you decide here." /> : (
            <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }}>
              {rows.map((a) => {
                const expert = a.purpose === "secondopinion";
                return (
                  <li key={a.id} className="stack" style={{ borderTop: "1px solid var(--line-1)", paddingTop: 12 }}>
                    <p><What a={a} />.</p>
                    <p className="small muted">{a.purpose_label}. {why(a.reason)} Asked {formatAbsolute(a.created_at)}. Decide before {formatAbsolute(a.expires_at)}.</p>
                    {expert && <p className="small">Say yes to this one in <Link href="/second-opinion">Second Opinion</Link>, next to the question it belongs to.</p>}
                    <div className="row">
                      {!expert && <ConfirmButton label="Approve" danger={false} className="btn-sm btn-primary" yesLabel="Approve once"
                        question={`${a.agent_name} can then agree to exactly this payment, one time. Test payments: no real money moves.`} onConfirm={() => decide(() => passport.approve(a.id), "Approved")} />}
                      <button type="button" className="btn btn-sm" disabled={act.busy} aria-label={`Say no to ${money(a.amount_minor, a.currency)} for ${a.agent_name}`}
                        onClick={() => decide(() => passport.reject(a.id), "You said no. It cannot ask for the same payment again for a day.")}>{expert ? "Dismiss" : "Say no"}</button>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </Async>
      </section>
      <section className="card stack" aria-labelledby="ap-past">
        <SectionHeading id="ap-past" glyph="forget">Earlier</SectionHeading>
        <Problem text={past.error} />
        <Async state={past.first} skeleton="row">
          {() => !old.length ? <p className="muted">Nothing yet.</p> : (
            <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }}>
              {old.map((a) => (
                <li key={a.id} className="spread" style={{ borderTop: "1px solid var(--line-1)", paddingTop: 12 }}>
                  <div><p><What a={a} past />.</p>
                    <p className="small muted">{STATES[a.state]} · {formatDate(a.decided_at ?? a.created_at)}{a.state === "approved" ? ` · the agent can use it until ${formatAbsolute(a.expires_at)}` : ""}</p></div>
                  {a.state === "approved" && <button type="button" className="btn btn-sm" disabled={act.busy} onClick={() => decide(() => passport.takeBack(a.id), "Approval taken back")}>Take back</button>}
                </li>
              ))}
            </ul>
          )}
        </Async>
        {past.more && <div><button type="button" className="btn btn-sm" disabled={past.busy} onClick={past.loadMore}>{past.busy ? "Loading…" : "Show older"}</button></div>}
      </section>
    </div>
  );
}
