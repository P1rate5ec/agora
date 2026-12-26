"use client";
import "@/styles/settle.css";
import { money } from "@/lib/api/surveys";
import { settleit, type Dispute } from "@/lib/api/settleit";
import { useApi } from "@/lib/useApi";
import { Async, PageHeader } from "@/components/ui";
import { NowBox } from "@/components/kit";
import { ConfirmButton } from "@/components/Confirm";
import { formatDay } from "@/lib/format";
import { Claims } from "./ClaimStep";
import { RecordResult, ResultStep } from "./ResultStep";
import { RunnerStep } from "./RunnerStep";
import { TestStep } from "./TestStep";
import { CLOSED, STATUS_LABEL, Stepper, turnText, useAction } from "./parts";
import { ReportContent } from "@/components/ReportContent";

/** What happens next, in plain words. */
export function nextText(d: Dispute): string {
  const has = (a: string) => d.actions.includes(a);
  if (has("accept")) return "Accept if you are willing to let one agreed test decide this.";
  if (d.status === "invited") return "They have 14 days to answer.";
  if (d.status === "negotiating") {
    if (has("sign")) return "Read the proposed test closely, then sign it or suggest changes.";
    if (has("unsign")) return "You signed. The test is sealed when the other side signs the same version.";
    if (has("propose_test")) return "Both claims are in. Propose the one test that would decide it.";
    return "Write your claim. It stays hidden until you have both submitted.";
  }
  if (d.status === "sealed") return has("approve_runner") ? "Agree to the proposed runner, or ask for someone else." : d.lab_user_id ? "The other side has to agree to the runner." : "The test is fixed. Now agree who runs it.";
  if (d.status === "lab_pending") return has("accept_run") ? "Decide whether you will run this test." : "The runner has 14 days to answer.";
  if (d.status === "running") return has("submit_result") ? "Run the test as written, then record what happened." : "The test is being run. You will be told when the result is in.";
  if (d.status === "resulted") return has("acknowledge") || has("contest") ? "Read the result, then acknowledge it or contest it." : "The record is complete.";
  return "This one is closed. Nothing more happens.";
}

function Controls({ d, reload }: { d: Dispute; reload: () => void }) {
  const { run, problem } = useAction(reload);
  const has = (a: string) => d.actions.includes(a);
  const them = d.you === "A" ? d.names.B : d.names.A;
  return (
    <div className="stack">
      {d.cancel_requested_by && d.status === "running" && (
        <p className="alert alert-warning" role="status">{d.cancel_requested_by === d.you ? "You" : them} asked to stop this test. It stops only if both agree.</p>
      )}
      {d.overdue && <p className="alert alert-warning" role="status">This run is overdue. You can drop it.</p>}
      {problem}
      <div className="row">
        {has("agree_stop") && <ConfirmButton label="Agree to stop" question="Stop the test for good?" yesLabel="Stop it" onConfirm={async () => { await run(() => settleit.withdraw(d.id)); }} />}
        {has("keep_running") && <button type="button" className="btn btn-sm" onClick={() => void run(() => settleit.keepRunning(d.id))}>{d.cancel_requested_by === d.you ? "Take back my request" : "Keep it running"}</button>}
        {has("request_stop") && <ConfirmButton label="Ask to stop the test" question="Ask the other side to stop it?" yesLabel="Ask" onConfirm={async () => { await run(() => settleit.withdraw(d.id)); }} />}
        {has("reject_runner") && d.status === "running" && <ConfirmButton label="Release the runner" question="Release this runner and choose another?" yesLabel="Release" onConfirm={async () => { await run(() => settleit.rejectRunner(d.id)); }} />}
        {has("step_down") && <ConfirmButton label="I cannot run it after all" question="Step down as the runner?" yesLabel="Step down" onConfirm={async () => { await run(() => settleit.stepDown(d.id)); }} />}
        {has("withdraw") && <ConfirmButton label="Withdraw" question="Withdraw from this disagreement? This cannot be undone." yesLabel="Withdraw" onConfirm={async () => { await run(() => settleit.withdraw(d.id)); }} />}
      </div>
    </div>
  );
}

export function DisputeView({ d, reload }: { d: Dispute; reload: () => void }) {
  const { run, problem } = useAction(reload);
  const page = d.page!;
  return (
    <div className="stack">
      <Stepper d={d} />
      <NowBox title={CLOSED.includes(d.status) ? STATUS_LABEL[d.status] : turnText(d).replace(/\.$/, "")} tone={CLOSED.includes(d.status) ? "wait" : d.turn === "you" || d.turn === "either" ? "turn" : "wait"}>
        <p>{nextText(d)}</p>
        <p className="small muted">{d.names.A} and {d.names.B}{d.runner_is === "third" && d.names.runner ? ` · runner: ${d.names.runner}` : ""}
          {d.fee ? ` · fee ${money(d.fee.amount_minor, d.fee.currency)}` : ""}
          {d.deadline_at && !CLOSED.includes(d.status) && d.status !== "resulted" ? ` · by ${formatDay(d.deadline_at)}` : ""}</p>
        {d.escrow_note && <p className="small muted">{d.escrow_note}{d.escrow_deal_id && <> · <a href={`/escrow/${encodeURIComponent(d.escrow_deal_id)}`}>Open the payment</a></>}</p>}
        {(d.actions.includes("accept") || d.actions.includes("decline")) && (
          <div className="row">
            {d.actions.includes("accept") && <button type="button" className="btn btn-primary" onClick={() => void run(() => settleit.respondInvite(d.id, true))}>Accept</button>}
            {d.actions.includes("decline") && <ConfirmButton label="Decline" question="Decline this invitation?" yesLabel="Decline" onConfirm={async () => { await run(() => settleit.respondInvite(d.id, false)); }} />}
          </div>
        )}
        {problem}
        <Controls d={d} reload={reload} />
      </NowBox>
      {d.status === "running" && d.actions.includes("submit_result") && <RecordResult d={d} reload={reload} />}
      {page.result && <ResultStep d={d} reload={reload} />}
      {(d.status === "sealed" || d.status === "lab_pending") && <RunnerStep d={d} reload={reload} />}
      {d.status !== "invited" && <TestStep d={d} reload={reload} />}
      {d.status !== "invited" && <Claims d={d} reload={reload} />}
      <p className="small muted">{page.note}</p>
      <div><ReportContent surface="settleit:record" id={d.id} what="this record" /></div>
    </div>
  );
}

export function SettleDetail({ id }: { id: string }) {
  const state = useApi(() => settleit.get(id), [id]);
  return (
    <div className="fx">
      <PageHeader title={state.data?.topic ?? "Settle It"} topBarTitle="Settle It" showTitleOnPhone back={{ href: "/settle-it", label: "Settle It" }} />
      {/* keep the screen in place while it refreshes after an action */}
      {state.data ? <DisputeView d={state.data} reload={state.reload} />
        : <Async state={state} skeleton="card">{() => null}</Async>}
    </div>
  );
}
