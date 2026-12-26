"use client";
// Outside Ear reports. Staff judge what one side of a conversation did; who it is stays sealed unless an admin opens it.
import { useState } from "react";
import { outsideear, type EarStaffReport, type EarStaffReportOpen } from "@/lib/api/outsideear";
import { dayOf, REPORT_REASONS } from "@/lib/outsideear/words";
import { SegmentedControl } from "@/components/kit";
import { Id, StaffAction, StaffPanel, StaffRow, StaffRows, useStaffList } from "../staffKit";

const SIDE: Record<string, string> = { requester: "Person who asked", adviser: "Adviser" };
const reasonOf = (r: string) => REPORT_REASONS.find((x) => x.value === r)?.label ?? "Something else";

export function OutsideEarQueue({ admin }: { admin: boolean }) {
  const [show, setShow] = useState<"open" | "resolved">("open");
  const q = useStaffList(() => outsideear.staffReports(show), [show]);
  return (
    <StaffPanel title="Outside Ear reports" state={q} isEmpty={(d) => d.length === 0} empty={show === "open" ? "No report is waiting." : "No handled reports. They are erased after a month."}
      note="These people were promised that nobody learns who they are. You can remove someone from Outside Ear without opening their identity."
      filter={<SegmentedControl label="Show" value={show} onChange={(x) => setShow(x as typeof show)} options={[{ value: "open", label: "Waiting" }, { value: "resolved", label: "Handled" }]} />}>
      {(d) => <StaffRows label="Outside Ear reports">{d.map((r) => <Row key={r.id} r={r} admin={admin} onDone={q.reload} />)}</StaffRows>}
    </StaffPanel>
  );
}

function Row({ r, admin, onDone }: { r: EarStaffReport; admin: boolean; onDone: () => void }) {
  const [read, setRead] = useState<EarStaffReportOpen | null>(null);
  const [who, setWho] = useState<{ user_id: string; display_name: string } | null>(null);
  const side = SIDE[r.reported_role] ?? "Someone";
  return (
    <StaffRow label={`About the ${side.toLowerCase()}: ${reasonOf(r.reason)}`} title={<>About the <strong>{side.toLowerCase()}</strong>: {reasonOf(r.reason)}</>}
      tags={r.resolution ? <span className="tag">{r.resolution === "remove" ? "removed" : "dismissed"}</span> : undefined}
      meta={<>{dayOf(r.reported_on)} · {r.has_messages ? "messages attached" : "no messages attached"}</>}
      actions={<>
        <StaffAction label="Read" title="Read this report?" confirm="Read it" reason effect={<p>You see the note{r.has_messages && " and the attached messages"}, without names. This is recorded in the staff log.</p>}
          run={async (v) => { setRead(await outsideear.staffOpen(r.id, v.reason!)); return "Opened below."; }} />
        {r.status === "open" && <StaffAction label="Dismiss" title="Dismiss this report?" confirm="Dismiss" effect={<p>Nothing happens to the person reported.</p>}
          run={async () => { await outsideear.staffResolve(r.id, "dismiss"); return "Dismissed."; }} onDone={onDone} />}
        {r.status === "resolved" && r.resolution === "remove" && <StaffAction label="Undo removal" title="Let this person use Outside Ear again?" confirm="Undo" effect={<p>They can ask and advise again. Conversations that ended stay closed.</p>}
          run={async () => { await outsideear.staffResolve(r.id, "dismiss"); return "They can use Outside Ear again."; }} onDone={onDone} />}
        {r.resolution !== "remove" && <StaffAction label="Remove from Outside Ear" title="Remove this person from Outside Ear?" confirm="Remove" danger
          effect={<p>Their questions and conversations here end, and they can no longer ask, advise or write. The rest of their account is not touched, and you do not learn who it is.</p>}
          run={async () => { await outsideear.staffResolve(r.id, "remove"); return "Removed."; }} onDone={onDone} />}
        {admin && <StaffAction label="Open identity" title="Open who this person is?" confirm="Open identity" danger reason
          effect={<p>Only for danger to someone, or when the whole account must be sanctioned. It breaks the promise made to this person, and it is recorded with your reason.</p>}
          run={async (v) => { setWho(await outsideear.staffIdentity(r.id, v.reason!)); return "Shown below."; }} />}
      </>}>
      {read && (
        <div className="stack">
          <p className="staff-row-text small"><strong>Note:</strong> {read.note || "none"}</p>
          {read.messages.map((m, i) => <p key={i} className="staff-row-text small"><strong>{SIDE[m.role] ?? "Unknown"}:</strong> {m.body}</p>)}
        </div>
      )}
      {who && <p className="small">This is <strong>{who.display_name || "a deleted account"}</strong> (<Id>{who.user_id}</Id>)</p>}
    </StaffRow>
  );
}
