"use client";
import { useState } from "react";
import { money } from "@/lib/api/surveys";
import { settleit, type Candidate, type Dispute } from "@/lib/api/settleit";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { Select } from "@/components/kit/Select";
import { useAction } from "./parts";

/** `known`: people from the viewer's own circle instead of a search for independent ones. */
function ThirdParty({ d, reload, known }: { d: Dispute; reload: () => void; known: boolean }) {
  const [q, setQ] = useState("");
  const [asked, setAsked] = useState("");
  const [pick, setPick] = useState<Candidate | null>(null);
  const [amount, setAmount] = useState("");
  const [currency, setCurrency] = useState("USD");
  const list = useApi(() => (known ? settleit.circle : settleit.candidates)(d.id, asked), [d.id, asked, known]);
  const { run, busy, problem } = useAction(reload);
  const paid = d.page!.paid_available;
  const minor = Math.round(Number(amount) * 100);
  const badFee = amount.trim() !== "" && !(Number.isFinite(minor) && minor > 0 && minor <= 10_000_000);
  const fee = paid && amount.trim() && !badFee ? { amount_minor: minor, currency } : undefined;
  return (
    <div className="stack">
      <p className="muted">{known ? `Your connections and the members of your groups. ${d.names[d.you === "A" ? "B" : "A"]} is told that you know the person, and has to agree. The record says so too.`
        : "Only people with no detectable tie to either of you are listed: no connection, shared group or shared paper."}</p>
      <form className="row" role="search" onSubmit={(e) => { e.preventDefault(); setPick(null); setAsked(q.trim()); }}>
        <input aria-label={known ? "Search by name" : "Search for a skill or field"} placeholder={known ? "Search by name" : "Search by skill or field"} value={q} maxLength={200} onChange={(e) => setQ(e.target.value)} style={{ flex: 1, minWidth: 0 }} />
        <button type="submit" className="btn">Search</button>
      </form>
      <Async state={list} skeleton="row" empty={(r) => !r.length} emptyState={<p className="muted">{known ? (asked ? "Nobody in your circle has that name." : "You have no connections or group members who could run it yet.")
        : "Nobody independent was found. Try other words, or ask someone you know. Only members who show their methods or topics to everyone can be found here."}</p>}>
        {(rows) => (
          <div role="radiogroup" aria-label="Possible runners" className="stack">
            {rows.map((c) => (
              <label key={c.user_id} className="check">
                <input type="radio" name="si-runner" checked={pick?.user_id === c.user_id} onChange={() => setPick(c)} />
                <span><strong>{c.display_name || "A member"}</strong>{c.why && <span className="small muted"> · {c.why}</span>}</span>
              </label>
            ))}
          </div>
        )}
      </Async>
      {paid ? (
        <fieldset className="field">
          <legend>Fee for the runner (optional)</legend>
          <div className="row">
            <input aria-label="Fee amount" inputMode="decimal" placeholder="0.00" value={amount} onChange={(e) => setAmount(e.target.value)} style={{ width: 120 }} />
            <Select aria-label="Currency" value={currency} onChange={setCurrency} options={["USD", "CAD", "EUR", "GBP"].map((c) => ({ value: c, label: c }))} />
          </div>
          <span className="hint">Whoever proposes the runner pays. When they accept, a draft payment opens in your deals; nothing is charged until you agree it there.</span>
          {badFee && <span role="alert" className="small alert-error-text">Enter an amount up to 100,000.00.</span>}
        </fieldset>
      ) : <p className="small muted">Paid tests are not available yet, so this is without a fee.</p>}
      {problem}
      <div>
        <ConfirmButton label={pick ? `Propose ${pick.display_name || "this person"}` : "Propose"} danger={false} className="btn-primary" disabled={!pick || busy || badFee}
          question={fee ? `Propose ${pick?.display_name}, and pay ${money(fee.amount_minor, fee.currency)} if they accept?` : `Propose ${pick?.display_name ?? ""}?`} yesLabel="Propose"
          onConfirm={async () => { if (pick) await run(() => settleit.proposeRunner(d.id, pick.user_id, fee, known)); }} />
      </div>
    </div>
  );
}

function knownBy(d: Dispute): string {
  const who = (d.runner_known_to ?? []).map((s) => (s === d.you ? "you" : d.names[s]));
  if (!who.length) return "";
  const t = `${who.join(" and ")} ${who.length === 1 && who[0] !== "you" ? "knows" : "know"} this person.`;
  return t.charAt(0).toUpperCase() + t.slice(1);
}

export function RunnerStep({ d, reload }: { d: Dispute; reload: () => void }) {
  const [mode, setMode] = useState<"" | "us" | "third" | "known">("");
  const { run, problem } = useAction(reload);
  const has = (a: string) => d.actions.includes(a);
  const them = d.you === "A" ? "B" : "A";
  const me = d.you === "B" ? d.party_b_id : d.party_a_id;
  const theirId = d.you === "B" ? d.party_a_id : d.party_b_id;
  const who = d.runner_is === "third" ? d.names.runner : d.runner_is === d.you ? "You" : d.runner_is ? d.names[d.runner_is] : null;
  return (
    <section className="card stack" aria-labelledby="si-runner">
      <h2 id="si-runner">Who runs it</h2>
      {who && <p>{d.status === "sealed" ? "Proposed: " : "Asked: "}<strong>{who}</strong>{d.fee && <> · fee {money(d.fee.amount_minor, d.fee.currency)}</>}</p>}
      {who && knownBy(d) && <p className="small muted">{knownBy(d)}</p>}
      {d.you_know_runner && has("approve_runner") && <p className="notice" role="note">You know this person too. If you agree, {d.names[them]} sees that. If you would rather not say so, choose someone else.</p>}
      {has("choose_runner") && !d.lab_user_id && (
        <>
          <div className="row" role="group" aria-label="Who should run the test">
            <button type="button" className="btn" aria-pressed={mode === "us"} onClick={() => setMode("us")}>One of us</button>
            <button type="button" className="btn" aria-pressed={mode === "third"} onClick={() => setMode("third")}>Someone independent</button>
            <button type="button" className="btn" aria-pressed={mode === "known"} onClick={() => setMode("known")}>Someone I know</button>
          </div>
          {mode === "us" && (
            <div className="stack">
              <p className="muted">No fee. The other side still has to agree, and can contest the result.</p>
              <div className="row">
                <button type="button" className="btn btn-primary" onClick={() => void run(() => settleit.proposeRunner(d.id, me))}>I will run it</button>
                <button type="button" className="btn" onClick={() => void run(() => settleit.proposeRunner(d.id, theirId))}>{d.names[them]} runs it</button>
              </div>
            </div>
          )}
          {(mode === "third" || mode === "known") && <ThirdParty key={mode} d={d} reload={reload} known={mode === "known"} />}
        </>
      )}
      {(has("accept_run") || has("decline_run")) && (
        <p className="notice">You are asked to run this test. Read it above. You record what happened; you do not decide who was right.{d.fee && ` The offered fee is ${money(d.fee.amount_minor, d.fee.currency)}.`}</p>
      )}
      {problem}
      <div className="row">
        {has("approve_runner") && <button type="button" className="btn btn-primary" onClick={() => void run(() => settleit.approveRunner(d.id, !!d.you_know_runner))}>{d.you_know_runner ? "Agree, and say that I know them" : "Agree"}</button>}
        {has("reject_runner") && <ConfirmButton label="Choose someone else" question="Turn this runner down?" yesLabel="Turn down" onConfirm={async () => { await run(() => settleit.rejectRunner(d.id)); }} />}
        {has("accept_run") && <button type="button" className="btn btn-primary" onClick={() => void run(() => settleit.answerRun(d.id, true))}>I will run it</button>}
        {has("decline_run") && <ConfirmButton label="Decline" question="Decline to run this test?" yesLabel="Decline" onConfirm={async () => { await run(() => settleit.answerRun(d.id, false)); }} />}
      </div>
    </section>
  );
}
