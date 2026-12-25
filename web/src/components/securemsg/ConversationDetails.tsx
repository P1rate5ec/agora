"use client";
import { useState } from "react";
import { moderation } from "@/lib/api/moderation";
import type { SecureDevice } from "@/lib/securemsg/client";
import { ConfirmButton } from "@/components/Confirm";
import { BottomSheet, SwitchRow } from "@/components/kit";
import { Select } from "@/components/kit/Select";
import { PersonPicker } from "./NewConversation";
import { ReportDialog } from "./ReportDialog";
import { VerifyContact } from "./VerifyContact";
import { Problem, useAction } from "./bits";

/** Safety numbers, members, disappearing time, mute, report, block, leave and delete. */
export function ConversationDetails({ device, thread, open, onClose, onNote, onGone, ttlChoices }: {
  device: SecureDevice; thread: string; open: boolean; onClose: () => void; onNote: (t: string) => void; onGone: () => void; ttlChoices: [number, string][];
}) {
  const { busy, error, run } = useAction();
  const [reporting, setReporting] = useState<string | null>(null);
  const [adding, setAdding] = useState<string[]>([]);
  const c = device.conversation(thread);
  if (!c) return null;
  const people = c.members.filter((u) => u !== device.userId).map((u) => device.contact(u));
  const group = c.kind === "group";
  const owner = group && c.owner === device.userId && !c.left;
  const other = people[0];
  return (
    <>
      <BottomSheet open={open && !reporting} onClose={onClose} title="Conversation details" width={560}>
        <div className="stack">
          <Problem error={error} />
          {people.map((p) => (
            <div key={p.user_id} className="sm-section">
              <VerifyContact device={device} c={p} />
              {group && (
                <div className="row">
                  <button type="button" className="btn btn-sm btn-ghost" onClick={() => setReporting(p.user_id)}>Report {p.name}</button>
                  {owner && <ConfirmButton label="Remove from group" yesLabel="Remove" question={`Remove ${p.name}? They keep what they already have.`} onConfirm={async () => { await run(() => device.changeMember(thread, "remove", p.user_id)); }} />}
                </div>
              )}
            </div>
          ))}
          {owner && c.members.length < 9 && (
            <div className="sm-section">
              <h3>Add people</h3>
              <PersonPicker device={device} chosen={adding} onChange={(ids) => setAdding(ids)} exclude={c.members} max={9 - c.members.length} />
              <div><button type="button" className="btn btn-sm" disabled={busy || !adding.length} onClick={() => void run(async () => { for (const u of adding) await device.changeMember(thread, "invite", u); setAdding([]); onNote("Invited. They get messages once they accept."); })}>Invite</button></div>
            </div>
          )}
          <div className="sm-section">
            <div className="field"><label htmlFor="sm-ttl">New messages disappear after</label>
              <Select id="sm-ttl" value={String(c.ttl)} onChange={(v) => void run(() => device.setOption(thread, { ttl: Number(v) }))} options={ttlChoices.map(([v, l]) => ({ value: String(v), label: l }))} />
              <span className="hint">They are deleted from the devices that got them. Someone can still copy or photograph a message before that.</span></div>
            <SwitchRow label="Quiet" hint="No unread count for this conversation" checked={!!c.muted} onChange={(e) => void run(() => device.setOption(thread, { muted: e.target.checked }))} />
          </div>
          <div className="sm-section">
            <div className="row">
              {!group && other && <button type="button" className="btn btn-sm" onClick={() => setReporting(other.user_id)}>Report {other.name}</button>}
              {!group && other && <ConfirmButton label={`Block ${other.name}`} yesLabel="Block" question={`Block ${other.name} everywhere on Agora? Messages from them that are still waiting are deleted.`}
                onConfirm={async () => { if (await run(() => moderation.block(other.user_id))) { onNote(`${other.name} is blocked.`); onClose(); } }} />}
              {group && !c.left && <ConfirmButton label="Leave the group" yesLabel="Leave" question="Leave this group? You keep the messages you have." onConfirm={async () => { if (await run(() => device.leaveGroup(thread))) onClose(); }} />}
              <ConfirmButton label={group && !c.left ? "Delete my copy of the messages" : "Delete this conversation"} yesLabel="Delete" question="Delete these messages from this device? Others keep their copies."
                onConfirm={async () => { if (await run(() => device.clear(thread))) onGone(); }} />
            </div>
          </div>
        </div>
      </BottomSheet>
      {reporting && <ReportDialog device={device} thread={thread} userId={reporting} onClose={() => setReporting(null)} onSent={() => { setReporting(null); onClose(); onNote("Report sent. Agora staff will look at it."); }} />}
    </>
  );
}
