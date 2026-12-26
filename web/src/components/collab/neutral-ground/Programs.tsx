"use client";
// Programs: one admin proposes, an admin of the other group reads and approves, then it runs in the sealed room.
import { useEffect, useState } from "react";
import { ConfirmButton } from "@/components/Confirm";
import { StatusTag } from "@/components/ui";
import { When } from "@/lib/format/When";
import { ng, type Room, type Run } from "./client";
import { LIST, NoSay, Part, Problem, useAction } from "./parts";
import { ProposeProgram } from "./ProposeProgram";
import { RUN_WORD, isLive, runHelp, seconds, sideName } from "./words";
import { ReportContent } from "@/components/ReportContent";

const DONE = new Set(["declined", "withdrawn", "outdated", "voided"]);

export function Programs({ room, runs, reload }: { room: Room; runs: Run[]; reload: () => void }) {
  const { busy, error, act } = useAction(reload);
  const [form, setForm] = useState<{ from?: Run } | null>(null);
  useEffect(() => {
    // The answer to an approval comes when the program has ended: show "Running" meanwhile.
    if (!busy) return;
    const t = setInterval(reload, 4000);
    return () => clearInterval(t);
  }, [busy, reload]);
  const newest = [...runs].reverse();
  const shown = newest.filter((r) => !DONE.has(r.status));
  const closed = newest.filter((r) => DONE.has(r.status));
  const canPropose = room.status === "open" && !!room.decides_for;
  const again = (r: Run) => setForm({ from: r });
  const card = (r: Run) => (
    <RunCard key={r.run_id} room={room} run={r} busy={busy} onAgain={canPropose ? () => again(r) : undefined}
      onApprove={() => act("approve", () => ng.approveRun(r.run_id))} onDecline={() => act("decline", () => ng.declineRun(r.run_id))} />
  );
  return (
    <Part title="Programs" id="ng-programs">
      <p className="small muted">
        {room.managed ? "What runs here was agreed where the room was opened."
          : room.run_approval ? "A program runs only after an admin of each group has read and approved it."
          : "You agreed on a room without approvals: an admin of either group can run a program at once."}{" "}
        It has no internet access and can write only the result files it names.
      </p>
      <Problem text={error} />
      {busy === "approve" && <p role="status" className="notice">Approved. The program is running; this can take until its time limit. You can leave this page.</p>}
      {shown.length === 0 && !form && <p className="muted">No program yet.</p>}
      {shown.length > 0 && <ul className="stack" style={LIST}>{shown.map(card)}</ul>}
      {closed.length > 0 && (
        <details><summary>Declined and out of date ({closed.length})</summary><ul className="stack" style={{ ...LIST, marginTop: 12 }}>{closed.map(card)}</ul></details>
      )}
      {canPropose && (form
        ? <ProposeProgram key={form.from?.run_id ?? "new"} room={room} from={form.from} onClose={() => setForm(null)} onDone={() => { setForm(null); reload(); }} poll={reload} />
        : <div><button type="button" className="btn btn-primary" onClick={() => setForm({})}>Propose a program</button></div>)}
      {room.status === "open" && <NoSay room={room} what="propose or approve programs" />}
    </Part>
  );
}

function RunCard({ room, run: r, busy, onApprove, onDecline, onAgain }: {
  room: Room; run: Run; busy: string | null; onApprove: () => Promise<unknown>; onDecline: () => Promise<unknown>; onAgain?: () => void;
}) {
  const mine = room.decides_for;
  const approvedByMe = !!mine && r.approved_by_groups.includes(mine);
  const open = r.status === "proposed" && room.status === "open";
  const help = runHelp(r);
  const title = r.summary || "Program without a description";
  return (
    <li className={`card stack${open && mine && !approvedByMe ? " unread" : ""}`}>
      <div className="spread">
        <h3 style={{ margin: 0, overflowWrap: "anywhere" }}>{title}</h3>
        <StatusTag status={r.status} label={RUN_WORD[r.status]} />
      </div>
      <p className="small muted">
        {r.proposed_by_group && <>Proposed by {room.my_group_ids.includes(r.proposed_by_group) ? "your group" : sideName(room, r.proposed_by_group)}{r.created_at ? ", " : ""}</>}
        {r.created_at && <When at={r.created_at} />}
        {r.duration_ms !== null && <> · ran for up to {seconds(r.duration_ms)}</>}
      </p>
      {help && <p className="notice">{help}</p>}
      {!mine && <div><ReportContent surface="neutralground:run" id={r.run_id} what="this program" /></div>}
      <details open={open && !approvedByMe}>
        <summary>{open && mine && !approvedByMe ? "Read what it does" : "What it runs"}</summary>
        <div className="stack" style={{ marginTop: 8 }}>
          <pre tabIndex={0} aria-label={`Code of: ${title}`} style={{ maxHeight: 360, overflow: "auto", margin: 0, fontSize: 13 }}><code>{r.program ?? r.command.join("\n")}</code></pre>
          {r.program && r.command.length > 2 && <p className="small">Started with: {r.command.slice(2).join(" ")}</p>}
          <p className="small">Result files: {r.output_files?.length ? r.output_files.join(", ") : "not named, so their names stay hidden until both groups sign"}
            {r.timeout_s ? `. Time limit: ${seconds(r.timeout_s * 1000)}` : ""}.</p>
        </div>
      </details>
      {open && mine && (approvedByMe ? (
        <div className="spread"><span className="small">Your group approved it. Waiting for the other group.</span>
          <ConfirmButton label="Withdraw it" yesLabel="Withdraw" disabled={busy !== null} question="Take this program back?" onConfirm={async () => { await onDecline(); }} /></div>
      ) : (
        <div className="stack">
          <p className="small">Check that the result files cannot give away more than you agreed. If you cannot read the code, ask a colleague who can.</p>
          <div className="row">
            <ConfirmButton label="Approve and run" yesLabel="Approve and run" danger={false} className="btn-primary" disabled={busy !== null}
              question="It will read both groups’ files now. Run it?" onConfirm={async () => { await onApprove(); }} />
            <ConfirmButton label="Decline" yesLabel="Decline" className="btn" disabled={busy !== null} question="Decline this program?" onConfirm={async () => { await onDecline(); }} />
          </div>
        </div>
      ))}
      {onAgain && !open && !isLive(r) && r.status !== "voided" && <div><button type="button" className="btn btn-sm" onClick={onAgain}>Propose it again</button></div>}
    </li>
  );
}
