"use client";
// Staff (admins): alarms. Traps are credentials and groups nobody has a reason to touch, so any use of one is a warning.
import { useState } from "react";
import { staffOps, type TrapKind } from "@/lib/api/staffOps";
import { timeAgo } from "@/components/ui";
import { Id, StaffAction, StaffPanel, StaffRow, StaffRows, useStaffList, words } from "../staffKit";

const KINDS: { value: TrapKind; label: string }[] = [
  { value: "api_key", label: "API key" }, { value: "agent_token", label: "AI agent token" }, { value: "s3_key", label: "Storage key" },
  { value: "ssh_key", label: "SSH key" }, { value: "webhook_secret", label: "Webhook secret" },
];

export function AlarmOps() {
  return <div className="stack"><Hits /><Traps /></div>;
}

function Hits() {
  const q = useStaffList(staffOps.trapHits);
  return (
    <StaffPanel title="Alarms" role="admin" state={q} isEmpty={(d) => d.length === 0} empty="No trap was touched."
      note="Someone used a trap. Treat each as a possible break-in and follow the incident runbook. Only a shortened network address is kept.">
      {(d) => (
        <StaffRows label="Alarms">
          {d.map((h) => <StaffRow key={h.id} title={<strong>{h.placement || words(h.source)}</strong>} tags={<span className="tag tag-accent">{words(h.response || "logged")}</span>}
            meta={<>{timeAgo(h.at)} · {words(h.source)} · from <code>{h.ip_prefix || "unknown"}</code>{h.path && <> · <code>{h.path}</code></>}{h.actor_user_id && <> · member <Id>{h.actor_user_id}</Id></>}</>} />)}
        </StaffRows>
      )}
    </StaffPanel>
  );
}

function Traps() {
  const q = useStaffList(staffOps.traps);
  const [made, setMade] = useState<{ secret: string; placement: string } | null>(null);
  return (
    <>
    <StaffPanel title="Traps" role="admin" state={q} isEmpty={(d) => d.length === 0} empty="No trap is set."
      actions={<>
        <StaffAction label="Make a trap" title="Make a trap credential?" confirm="Make it"
          effect={<p>Agora makes a credential that opens nothing. Anyone who tries it raises an alarm to all admins. It is shown once, here: put it where only an intruder would find it.</p>}
          fields={[{ name: "kind", label: "Kind", options: KINDS, required: true }, { name: "placement", label: "Where you will put it", required: true, hint: "Only admins see this. It is how you will know which one was touched." }]}
          run={async (v) => { const t = await staffOps.mintTrap(v.kind as TrapKind, v.placement!); setMade({ secret: t.secret, placement: t.placement }); return "Made. Copy it now: it is shown once."; }} onDone={q.reload} />
        <StaffAction label="Mark a trap group" title="Mark a group as a trap?" confirm="Mark group" danger
          effect={<p>Anyone who opens this group from now on raises an alarm. Only use a group no real member belongs to.</p>}
          fields={[{ name: "group", label: "Group id", required: true, maxLength: 64 }, { name: "label", label: "Label" }]}
          run={async (v) => { await staffOps.markTrapGroup(v.group!, v.label ?? ""); return "The group is a trap now."; }} />
        <StaffAction label="Unmark a trap group" title="Unmark a trap group?" confirm="Unmark"
          effect={<p>Opening this group no longer raises an alarm. The group itself stays.</p>} fields={[{ name: "group", label: "Group id", required: true, maxLength: 64 }]}
          run={async (v) => ((await staffOps.unmarkTrapGroup(v.group!)).removed ? "The group is no longer a trap." : "That group was not a trap.")} />
      </>}>
      {(d) => (
          <StaffRows label="Traps">
            {d.map((t) => <StaffRow key={t.id} label={`Trap ${t.prefix}`} title={<>{KINDS.find((k) => k.value === t.kind)?.label ?? words(t.kind)} <code>{t.prefix}…</code></>}
              tags={<span className="tag">{t.active ? "set" : "retired"}</span>} meta={<>{t.placement} · {timeAgo(t.created_at)}</>}
              actions={t.active && <StaffAction label="Retire" name={`Retire trap ${t.prefix}`} title="Retire this trap?" confirm="Retire" effect={<p>Using it no longer raises an alarm. Remove it from {t.placement} as well.</p>}
                run={async () => { await staffOps.retireTrap(t.id); return "Retired."; }} onDone={q.reload} />} />)}
          </StaffRows>
      )}
    </StaffPanel>
    {made && (
      <section className="card stack" aria-label="New trap credential">
        <p className="flush"><strong>Copy this now.</strong> It is shown once and Agora does not keep it. Put it here: {made.placement}.</p>
        <code className="staff-id">{made.secret}</code>
        <div className="row"><button type="button" className="btn btn-sm" onClick={() => setMade(null)}>I have copied it</button></div>
      </section>
    )}
    </>
  );
}
