"use client";
import { useState } from "react";
import { grantshelf, type LentLoan } from "@/lib/api/grantshelf";
import { useApi } from "@/lib/useApi";
import { formatAbsolute } from "@/lib/format";
import type { Identity } from "@/lib/vault/crypto";
import { markCode } from "@/lib/vault/entries";
import { ConfirmButton } from "@/components/Confirm";
import { Async, EmptyState, StatusTag } from "@/components/ui";
import { ApproveLoan } from "./ApproveLoan";
import { grantName, message, PART_LABELS, PenName, STAGES, STATES } from "./shared";
import { ReportContent } from "@/components/ReportContent";

const EVENTS: Record<string, string> = { view: "Opened", denied_terms: "Tried to open it before accepting the terms", denied_expired: "Tried to open it after the time limit",
  denied_revoked: "Tried to open it after you ended the loan" };

/** The lender's side: requests to answer, running loans, and what happened with each. */
export function LoanRequests({ identity }: { identity: Identity | null }) {
  const list = useApi(() => grantshelf.incoming(), []);
  const [panel, setPanel] = useState<{ id: string; what: "approve" | "history" } | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  async function act(fn: () => Promise<unknown>, done: string) {
    setErr(null);
    setNote(null);
    try {
      await fn();
      setPanel(null);
      setNote(done);
    } catch (x) {
      setErr(message(x));
    }
    list.reload();
  }
  return (
    <div className="stack">
      {note && <p role="status" className="alert">{note}</p>}
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      <section className="card stack" aria-labelledby="lr-h">
        <h2 id="lr-h">Requests and loans</h2>
        <Async state={list} skeleton="row" empty={(d) => d.length === 0} emptyState={<EmptyState k="shelf" title="No requests yet" text="When someone asks to borrow from your shelf, you answer here." />}>
          {(rows) => (
            <ul className="vault-rows">
              {[...rows].sort((a, b) => Number(b.state === "requested") - Number(a.state === "requested")).map((l) => (
                <li key={l.id} className="stack">
                  <div>
                    <div className="vault-row-title">{PART_LABELS[l.part]}{l.application ? `, ${grantName(l.application)}` : ""}</div>
                    <div className="row small"><StatusTag status={l.state} label={STATES[l.state]} /><span className="muted">Asked {formatAbsolute(l.requested_at)}</span></div>
                  </div>
                  <Borrower l={l} />
                  {l.message && <blockquote className="small" style={{ margin: 0, overflowWrap: "anywhere" }}>{l.message}</blockquote>}
                  <div><ReportContent surface="grantshelf:loan" id={l.id} what="this message" /></div>
                  {l.state === "active" && (
                    <p className="small muted">Until {formatAbsolute(l.expires_at!)} · {l.terms_accepted ? "accepted the terms" : "has not accepted the terms yet"} · {l.views === 0 ? "not opened" : l.views === 1 ? "opened once" : `opened ${l.views} times`}{l.watermark_id && ` · code ${markCode(l.watermark_id)}`}
                      {l.key_changed && " · their key changed since, so they cannot open it any more"}</p>
                  )}
                  {l.thanks_note && <p className="alert small">They wrote: {l.thanks_note}</p>}
                  <div className="row">
                    {l.state === "requested" && <button type="button" className="btn btn-sm btn-primary" aria-expanded={panel?.id === l.id} onClick={() => setPanel({ id: l.id, what: "approve" })}>Approve</button>}
                    {l.state === "requested" && <ConfirmButton label="Decline" yesLabel="Decline" question="Decline this request? They are told, without a reason." onConfirm={() => act(() => grantshelf.decline(l.id), "Declined.")} />}
                    {l.state === "active" && <ConfirmButton label="End the loan" yesLabel="End it" question="End this loan now?" onConfirm={() => act(() => grantshelf.revoke(l.id), "The loan has ended.")} />}
                    {(l.views > 0 || l.state === "active") && (
                      <button type="button" className="btn btn-sm" aria-expanded={panel?.id === l.id && panel.what === "history"}
                        onClick={() => setPanel(panel?.id === l.id && panel.what === "history" ? null : { id: l.id, what: "history" })}>History</button>
                    )}
                  </div>
                  {panel?.id === l.id && panel.what === "approve" && l.state === "requested" && (identity
                    ? <ApproveLoan loan={l} identity={identity} onCancel={() => setPanel(null)} onDone={() => void act(async () => undefined, "Lent. They can open it once they accept the terms.")} />
                    : <p role="note" className="alert alert-warning">Unlock your vault key at the top of this page to approve. It is needed to pass the text on.</p>)}
                  {panel?.id === l.id && panel.what === "history" && <History loan={l.id} />}
                </li>
              ))}
            </ul>
          )}
        </Async>
        {!!list.data?.length && <p className="small muted">Blocking somebody does not end a loan, because that would show who is behind the pen name. End the loan here instead. You get no new requests from people you blocked.</p>}
      </section>
    </div>
  );
}

function Borrower({ l: { borrower: b } }: { l: LentLoan }) {
  const about = [b.career_stage && (STAGES[b.career_stage] ?? null), ...b.fields].filter(Boolean).join(", ");
  return <p className="small">From <PenName who={b} fallback="a member without a pen name" />{about ? ` · ${about}` : " · their profile does not show you their field"}</p>;
}

function History({ loan }: { loan: string }) {
  const log = useApi(() => grantshelf.history(loan), [loan]);
  return (
    <div className="vault-panel stack">
      <Async state={log} skeleton="line" empty={(d) => d.length === 0} emptyState={<p className="small muted">Not opened yet.</p>}>
        {(rows) => <ul className="vault-rows small" aria-label="Loan history">{rows.slice().reverse().map((r, i) => <li key={i} className="spread"><span>{EVENTS[r.action] ?? "Tried to open it"}</span><span className="muted">{formatAbsolute(r.at)}</span></li>)}</ul>}
      </Async>
      <p className="small muted">&quot;Opened&quot; means the encrypted text was sent to their device. Agora cannot see whether they read it, or kept a copy.</p>
    </div>
  );
}
