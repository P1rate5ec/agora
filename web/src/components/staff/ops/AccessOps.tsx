"use client";
// Staff: who used staff powers and why (admins), and requests to look at a member's private content, which a second
// staff member decides. The server refuses deciding your own request.
import { useState } from "react";
import { staffOps, type AccessRequest, type StaffLogRow } from "@/lib/api/staffOps";
import { timeAgo } from "@/components/ui";
import { Id, StaffAction, StaffPanel, StaffRow, StaffRows, useStaffList, words } from "../staffKit";

export function AccessOps({ admin }: { admin: boolean }) {
  return <div className="stack"><Requests />{admin && <StaffLog />}</div>;
}

function Requests() {
  const q = useStaffList(staffOps.accessRequests);
  return (
    <StaffPanel title="Requests to see private content" state={q} isEmpty={(d) => d.length === 0} empty="No request is waiting for you."
      note="Nobody on staff opens a member's private content alone. Your own requests are not listed: a colleague decides them."
      actions={<StaffAction label="Ask for access" title="Ask to see private content" confirm="Send request" reason
        reasonLabel="Why you need it (your colleague and the staff log see this)"
        effect={<p>A different staff member decides. If they agree you can open exactly this one thing for a few minutes, and the member can see that staff looked.</p>}
        fields={[{ name: "action", label: "Staff action", required: true, maxLength: 80, hint: "The name the tool gave when it refused." },
          { name: "subject", label: "Member id", required: true, maxLength: 64 },
          { name: "type", label: "Kind of thing", maxLength: 64 }, { name: "id", label: "Its id", maxLength: 128 }]}
        run={async (v) => {
          await staffOps.requestAccess({ action: v.action!, subject_user_ids: [v.subject!], resource_type: v.type ?? "", resource_id: v.id ?? "", reason: v.reason! });
          return "Request sent. A different staff member must decide it before it expires.";
        }} onDone={q.reload} />}>
      {(d) => <StaffRows label="Requests to see private content">{d.map((r) => <Request key={r.id} r={r} onDone={q.reload} />)}</StaffRows>}
    </StaffPanel>
  );
}

function Request({ r, onDone }: { r: AccessRequest; onDone: () => void }) {
  const what = <>{words(r.action)}{r.resource_type && <> on {words(r.resource_type)} <Id>{r.resource_id}</Id></>}</>;
  const until = new Date(r.expires_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  return (
    <StaffRow label={`Request ${r.id}`} title={what} meta={<>asked by {r.requester_role} <Id>{r.requester_id}</Id> · about {r.subject_user_ids.length
      ? r.subject_user_ids.map((u) => <span key={u}><Id>{u}</Id> </span>) : "no member"} · decide before {until}</>}
      actions={<>
        <StaffAction label="Refuse" name={`Refuse request ${r.id}`} title="Refuse this request?" confirm="Refuse" effect={<p>They cannot open it. They can ask again with a better reason.</p>}
          run={async () => { await staffOps.decideAccess(r.id, false); return "Refused."; }} onDone={onDone} />
        <StaffAction label="Allow" name={`Allow request ${r.id}`} title="Allow this access?" confirm="Allow once" danger
          effect={<><p>The {r.requester_role} <Id>{r.requester_id}</Id> can open this private content for a few minutes: {what}.</p><p>Your name is kept with it in the staff log.</p></>}
          run={async () => { await staffOps.decideAccess(r.id, true); return "Allowed. The access ends by itself."; }} onDone={onDone} />
      </>}>
      <p className="staff-row-text small">{r.reason}</p>
    </StaffRow>
  );
}

const PAGE = 50;
function StaffLog() {
  const [offset, setOffset] = useState(0);
  const q = useStaffList(() => staffOps.log(PAGE, offset), [offset]);
  return (
    <StaffPanel title="Staff log" role="admin" state={q} isEmpty={(d) => d.length === 0 && offset === 0} empty="No staff action has been logged."
      note="Every use of a staff power, newest first. Opening this list is logged too."
      actions={(offset > 0 || q.data?.length === PAGE) && <>
        <button type="button" className="btn btn-sm" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Newer</button>
        <button type="button" className="btn btn-sm" disabled={(q.data?.length ?? 0) < PAGE} onClick={() => setOffset(offset + PAGE)}>Older</button>
      </>}>
      {(d) => <StaffRows label="Staff log">{d.map((r) => <LogRow key={r.id} r={r} />)}</StaffRows>}
    </StaffPanel>
  );
}

function LogRow({ r }: { r: StaffLogRow }) {
  return (
    <StaffRow title={<code>{r.action}</code>} tags={r.break_glass_id ? <span className="tag tag-accent">private content</span> : undefined}
      meta={<>{timeAgo(r.at)} · {r.role} <Id>{r.staff_user_id}</Id>{r.resource_type && <> · {words(r.resource_type)} <Id>{r.resource_id}</Id></>}
        {r.subject_user_ids.length > 0 && <> · about {r.subject_user_ids.length === 1 ? <Id>{r.subject_user_ids[0]}</Id> : `${r.subject_user_ids.length} members`}</>}</>}>
      {r.reason && <p className="staff-row-text small">{r.reason}</p>}
    </StaffRow>
  );
}
