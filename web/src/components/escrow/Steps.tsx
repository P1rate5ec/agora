"use client";
// The steps of a deal: deliver, look, approve, send back with what is missing, and where each step's money is.
import { useState } from "react";
import { escrow, type Deal, type Milestone } from "@/lib/api/escrow";
import { formatAbsolute } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { StatusTag } from "@/components/ui";
import { Ask, FilePrints, PrintList, Section, Text, type Part, type Print } from "./parts";
import { conditionWord, feeOf, money, stepWord } from "./words";

export function Steps({ deal, act }: Part) {
  const ms = deal.milestones ?? [];
  const one = ms.length === 1;
  return (
    <Section title={one ? "Delivery" : `Steps (${ms.length})`} glyph="tasks">
      <ol className="esc-steps">
        {ms.map((m) => (
          <li key={m.id} className="esc-step" aria-label={`Step ${m.position + 1}`}>
            <div className="esc-step-head"><strong>{one ? "" : `${m.position + 1}. `}{m.description || `Step ${m.position + 1}`}</strong>
              <span className="row"><StatusTag status={m.state} label={stepWord(m.state)} /><span className="esc-amount">{money(m.amount_minor, deal.currency)}</span></span></div>
            <StepBody deal={deal} act={act} m={m} />
          </li>
        ))}
      </ol>
    </Section>
  );
}

function StepBody({ deal, act, m }: Part & { m: Milestone }) {
  const buyer = deal.your_role === "buyer", seller = deal.your_role === "seller";
  const live = deal.state === "funded" || deal.state === "in_progress";
  const ev = m.evidence ?? {};
  const wrongFile = m.state === "delivered" && !!m.check?.automatic && !m.check.passed;
  return (
    <>
      <p className="small muted flush">Accepted when: {conditionWord(m.condition).toLowerCase()}.{m.deadline ? ` Date: ${formatAbsolute(m.deadline)}.` : ""}</p>
      {typeof m.params?.sha256 === "string" && <p className="small muted flush">Agreed file fingerprint: <code className="esc-break">{m.params.sha256}</code></p>}
      {(ev.changes ?? []).map((c, i) => <blockquote key={i} className="small esc-quote"><strong>Changes asked for on {formatAbsolute(c.at)}</strong><br />{c.note}</blockquote>)}
      {m.state === "pending" && live && (ev.changes_due || m.auto_refund_at) && <p className="small flush">Goes back to the buyer if it is not delivered by <strong>{formatAbsolute(m.auto_refund_at ?? ev.changes_due!)}</strong>.</p>}
      {ev.delivered_at && m.state !== "pending" && (
        <div className="stack">
          <p className="small flush">Delivered {formatAbsolute(ev.delivered_at)}{m.state === "delivered" && live && m.auto_release_at && !wrongFile && !deal.contested ? <>. Paid to the seller on <strong>{formatAbsolute(m.auto_release_at)}</strong> if the buyer says nothing.</> : "."}</p>
          {ev.note && <blockquote className="small esc-quote">{ev.note}</blockquote>}
          <PrintList prints={ev.sha256 ?? []} label={`Fingerprints of step ${m.position + 1}`} />
          {m.check?.automatic && m.state === "delivered" && <p className={`small flush${m.check.passed ? "" : " alert-error-text"}`}>{m.check.passed ? "The agreed check passes." : `The agreed check does not pass yet: ${m.check.why}.`}</p>}
        </div>
      )}
      <Money deal={deal} m={m} />
      {!deal.contested && live && (
        <div className="esc-actions">
          {seller && (m.state === "pending" || wrongFile) && <Deliver deal={deal} act={act} m={m} again={wrongFile || !!ev.changes?.length} />}
          {(buyer || seller) && m.state === "delivered" && m.check?.automatic && m.check.passed && (
            <Ask primary label="Pay out now" name={`Pay out step ${m.position + 1} now`} title="Pay this step now?" yes="Pay out" onYes={() => act(() => escrow.releaseOnCheck(deal.id, m.id), "Payment ordered")}>
              <PayOut deal={deal} m={m} /><p className="small muted flush">The agreed check passed, so no approval is needed. This cannot be taken back.</p>
            </Ask>)}
          {buyer && m.state === "delivered" && !m.check?.automatic && <Approve deal={deal} act={act} m={m} />}
          {buyer && m.state === "delivered" && <Changes deal={deal} act={act} m={m} />}
        </div>
      )}
      {(buyer || seller) && m.state === "payout_failed" && (
        <div className="esc-actions">
          <Ask primary label="Send the payment again" name={`Send the payment of step ${m.position + 1} again`} title="Send this payment again?" yes="Send again" onYes={() => act(() => escrow.retryPayout(deal.id, m.id), "Sent again")}>
            <p className="flush">The payment partner could not complete it, or the bank returned it. It is sent again to the same place; nobody can change the destination here.</p>
            <p className="small muted flush">{seller ? "Check first that your payout account at the partner is complete." : "If it fails again, ask the seller to check their payout account."}</p>
          </Ask>
        </div>
      )}
    </>
  );
}

function PayOut({ deal, m }: { deal: Deal; m: Milestone }) {
  const fee = feeOf(m.amount_minor, deal.fee_bps ?? 0);
  const billed = deal.rail === "card" && !deal.buyer_group_id;
  return (
    <dl className="esc-sum">
      <div><dt>To the seller</dt><dd>{money(billed ? m.amount_minor : m.amount_minor - fee, deal.currency)}</dd></div>
      <div><dt>Agora&apos;s fee{billed ? ", billed to the seller separately" : ""}</dt><dd>{money(fee, deal.currency)}</dd></div>
      {deal.rail === "crypto" && <div><dt>Network fee</dt><dd>taken from the seller&apos;s part</dd></div>}
    </dl>
  );
}

/** Where the money of a settled or moving step went, in exact amounts. */
function Money({ deal, m }: { deal: Deal; m: Milestone }) {
  const p = m.payout ?? {};
  if (!p.outcome || p.gross === undefined) return null;
  const parts = [p.buyer_refund ? `${money(p.buyer_refund, deal.currency)} back to the buyer` : "", p.seller_net ? `${money(p.seller_net, deal.currency)} for the seller` : "", p.fee ? `${money(p.fee, deal.currency)} Agora fee` : ""].filter(Boolean);
  return <p className="small flush">{m.state === "releasing" ? "On its way: " : m.state === "payout_failed" ? "Stopped: " : "Settled: "}{parts.join(", ")}.{p.outcome === "chargeback" ? " Returned by the buyer's bank." : ""}{p.txid ? <> Transaction <code className="esc-break">{p.txid}</code></> : null}</p>;
}

function Deliver({ deal, act, m, again }: Part & { m: Milestone; again: boolean }) {
  const [note, setNote] = useState("");
  const [files, setFiles] = useState<Print[]>([]);
  const want = typeof m.params?.sha256 === "string" ? m.params.sha256 : null;
  const needs = m.condition === "hash_match";
  const right = !want || files.some((f) => f.sha256 === want);
  return (
    <Ask primary label={again ? "Deliver again" : "Deliver"} name={`${again ? "Deliver again" : "Deliver"} step ${m.position + 1}`} title={`Deliver: ${m.description || deal.title}`} yes="Mark as delivered"
      ready={needs ? files.length > 0 : !!note.trim() || files.length > 0} onYes={() => act(() => escrow.deliver(deal.id, m.id, note.trim(), files.map((f) => f.sha256)), "Delivered. The buyer was told.")}>
      <Text label="What you delivered, and where it is" value={note} onChange={setNote} hint="For example: report and notebook, sent in our chat today." />
      <FilePrints value={files} onChange={setFiles} label={needs ? "The agreed file" : "Files (optional)"} />
      {files.length > 0 && !right && <p role="alert" className="small alert-error-text flush">None of these is the agreed file. You can deliver anyway and correct it later, but this step is not paid until the agreed file is delivered.</p>}
      <p className="small muted flush">{needs ? "The agreed file is recognised by its fingerprint; then the step can be paid at once." : "The buyer then has the review time to approve it, ask for changes or open a dispute."}</p>
    </Ask>
  );
}

function Approve({ deal, act, m }: Part & { m: Milestone }) {
  return (
    <Ask primary label="Approve and pay" name={`Approve step ${m.position + 1} and pay`} title="Accept this delivery?" yes={`Accept and pay ${money(m.amount_minor, deal.currency)}`} onYes={() => act(() => escrow.approve(deal.id, m.id), "Accepted")}>
      <p className="flush">You accept <strong>{m.description || deal.title}</strong>.</p>
      <PayOut deal={deal} m={m} />
      <p className="small muted flush">{deal.rail === "crypto" ? "You then sign the payment in your own wallet, and the seller signs too." : "The money is paid out now."} This cannot be taken back, so check the work first.</p>
    </Ask>
  );
}

function Changes({ deal, act, m }: Part & { m: Milestone }) {
  const [note, setNote] = useState("");
  const o = useApi(() => escrow.options().catch(() => undefined), []);
  const max = o.data?.max_change_rounds ?? 3, used = Number(m.evidence?.rounds ?? 0);
  if (used >= max) return <span className="small muted">You asked for changes {used} times, the most a step allows. Approve it, or open a dispute.</span>;
  return (
    <Ask label="Ask for changes" name={`Ask for changes to step ${m.position + 1}`} title="What should change?" yes="Send back" ready={!!note.trim()} onYes={() => act(() => escrow.requestChanges(deal.id, m.id, note.trim()), "Sent back to the seller")}>
      <Text label="What is missing or wrong, compared with the terms" value={note} onChange={setNote} rows={4} />
      <p className="small muted flush">The step goes back to the seller, who gets at least one more review time to answer. You can do this {max - used} more {max - used === 1 ? "time" : "times"}. Nothing is paid meanwhile.</p>
    </Ask>
  );
}

