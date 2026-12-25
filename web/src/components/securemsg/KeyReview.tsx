"use client";
import { useState } from "react";
import type { ContactView, SecureDevice } from "@/lib/securemsg/client";
import { Glyph } from "@/components/Glyph";
import { ConfirmButton } from "@/components/Confirm";
import { Fingerprint, Problem, list, useAction } from "./bits";
import { COMPARE, SafetyNumber } from "./VerifyContact";

function what(c: ContactView): { title: string; text: string } {
  const n = c.fresh.length;
  const devices = n === 1 ? "a new device" : `${n} new devices`;
  if (c.alarm === "history") {
    return { title: `Something is wrong with ${c.name}'s keys`,
      text: `The record of ${c.name}'s devices no longer matches what this browser saw before. That should never happen by itself. Someone may be trying to read your messages.` };
  }
  if (c.alarm === "reset") {
    return { title: `${c.name} started over with new keys`, text: `This happens when someone loses all their devices. It is also what it looks like when someone takes over an account. Ask ${c.name} another way before you go on.` };
  }
  if (n && c.fresh.every((p) => p.endorsed)) return { title: `${c.name} added ${devices}`, text: `It was approved from a device of ${c.name} that you already accept.` };
  return { title: `${c.name} has ${devices}`, text: `Agora lists ${devices} for ${c.name} that no device you know has approved. It may be theirs, or someone may be trying to read your messages.` };
}

/** Nothing goes to this person until the member decides here. For someone verified before, only comparing again (or
 * first giving up the verification) unblocks them. */
export function KeyReview({ device, c, onDone }: { device: SecureDevice; c: ContactView; onDone?: (text: string) => void }) {
  const { busy, error, run } = useAction();
  const [comparing, setComparing] = useState(false);
  const shown = c.fresh.map((p) => p.fpr);
  const { title, text } = what(c);
  const strong = c.was_verified || c.alarm !== null || c.fresh.some((p) => !p.endorsed);
  const accept = (compared: boolean) => run(async () => {
    const r = await device.accept(c.user_id, shown, compared);
    onDone?.(r.received ? `Accepted. ${r.received} waiting message${r.received === 1 ? " is" : "s are"} now in the conversation.` : r.rejected ? `Accepted. ${r.rejected} waiting message${r.rejected === 1 ? "" : "s"} could not be verified and ${r.rejected === 1 ? "was" : "were"} deleted unread.` : "Accepted.");
  });
  return (
    <section className={`sm-review${strong ? " is-strong" : ""}`} role="alert" aria-label={`Review the keys of ${c.name}`}>
      <h3><Glyph k={strong ? "danger" : "caution"} /> {title}</h3>
      <p>{text}</p>
      <p><strong>Nothing is sent to {c.name} until you decide.</strong>{c.was_verified && ` You had verified ${c.name}, so compare the new number before you go on.`}</p>
      {c.fresh.length > 0 && <details><summary className="small">New fingerprint{c.fresh.length === 1 ? "" : "s"}</summary>{c.fresh.map((p) => <p key={p.fpr}><Fingerprint value={p.fpr} /></p>)}</details>}
      {comparing && c.safety_number && <><p className="small muted">{COMPARE}</p><SafetyNumber value={c.safety_number} /></>}
      {comparing && !c.safety_number && <p className="small">{c.name} has no device now, so there is nothing to compare yet.</p>}
      <Problem error={error} />
      <div className="row">
        {comparing
          ? <button type="button" className="btn btn-sm btn-primary" disabled={busy || !c.safety_number} onClick={() => void accept(true)}>The numbers match</button>
          : <button type="button" className="btn btn-sm btn-primary" onClick={() => setComparing(true)}>Compare the number</button>}
        {!c.was_verified && <ConfirmButton label="Accept without comparing" danger={strong} disabled={busy} yesLabel="Accept" question={`Accept the new keys of ${c.name} without checking?`} onConfirm={async () => { await accept(false); }} />}
        {c.was_verified && <ConfirmButton label="Give up the verification" danger disabled={busy} yesLabel="Give it up" question={`${c.name} will count as not verified. You still decide about the new keys afterwards.`} onConfirm={async () => { await run(() => device.verify(c.user_id, null)); }} />}
        {c.fresh.length > 0 && c.devices.length > 0 && c.alarm !== "history" && (
          <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void run(async () => { await device.refuse(c.user_id, shown); onDone?.(`You keep writing to the devices of ${c.name} that you already know.`); })}>Use only the devices I know</button>
        )}
      </div>
    </section>
  );
}

/** People Agora lists in a group whom this member has not accepted. */
export function JoiningReview({ device, thread, users }: { device: SecureDevice; thread: string; users: string[] }) {
  const { busy, error, run } = useAction();
  const names = list(users.map((u) => device.name(u)));
  return (
    <section className="sm-review" role="alert" aria-label="Review new group members">
      <h3><Glyph k="caution" /> {names} {users.length === 1 ? "is" : "are"} now in this group</h3>
      <p>{users.length === 1 ? "They" : "They all"} will be able to read what you write here from now on, not what was written before. <strong>Nothing is sent until you decide.</strong></p>
      <Problem error={error} />
      <div className="row">
        <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={() => void run(() => device.acceptMembers(thread, users))}>OK, include {users.length === 1 ? "them" : "them all"}</button>
        <ConfirmButton label="Leave the group" yesLabel="Leave" question="Leave this group? You keep the messages you have." onConfirm={async () => { await run(() => device.leaveGroup(thread)); }} />
      </div>
    </section>
  );
}
