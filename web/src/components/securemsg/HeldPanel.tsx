"use client";
import { useEffect, useState } from "react";
import type { SecureDevice } from "@/lib/securemsg/client";
import type { HeldItem } from "@/lib/securemsg/types";
import { ConfirmButton } from "@/components/Confirm";
import { Fingerprint, PaneHead, Problem, useAction, useDevice } from "./bits";

const WHY: Record<HeldItem["reason"], string> = {
  new_key: "Written on a device you have not accepted yet. Open the conversation and review the new keys; the messages then appear by themselves.",
  refused_key: "Written on a device you chose not to accept.",
  unknown_sender: "Agora no longer lists this person's devices for you, for example because you are not connected any more. This browser never knew the key, so it cannot tell whether the message is really from them.",
  group: "For a group you are not in here, or from someone in it you have not accepted.",
  clock: "Its date does not fit this device's clock. Check that the date and time here are right. If they are, the sender's clock is wrong. It opens by itself once the time fits.",
};

/** Messages kept aside, still encrypted, until the member decides. Nothing in here has been opened. */
export function HeldPanel({ device, onBack, onOpen, onNote }: { device: SecureDevice; onBack: () => void; onOpen: (user: string) => void; onNote: (t: string) => void }) {
  const version = useDevice(device);
  const [rows, setRows] = useState<{ key: string; user: string; reason: HeldItem["reason"]; fpr: string | null; count: number }[] | null>(null);
  const { busy, error, run, setError } = useAction();
  useEffect(() => {
    let alive = true;
    device.heldItems().then((items) => {
      const by = new Map<string, { key: string; user: string; reason: HeldItem["reason"]; fpr: string | null; count: number }>();
      for (const { item } of items) {
        const fpr = item.item.sender_device?.fingerprint ?? null;
        const key = `${item.from_user}|${item.reason}|${fpr}`;
        const g = by.get(key) ?? { key, user: item.from_user, reason: item.reason, fpr, count: 0 };
        g.count++;
        by.set(key, g);
      }
      if (alive) setRows([...by.values()]);
    }).catch((e: unknown) => { if (alive) setError(e); });
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [device, version]);
  return (
    <section className="stack" aria-label="Messages kept aside">
      <PaneHead title="Kept aside" onBack={onBack} />
      <p className="small muted">These messages are in this browser, still locked, each for the reason below. Nobody was told that they are waiting.</p>
      <Problem error={error} />
      {rows?.length === 0 && <p className="small">Nothing is waiting.</p>}
      <ul className="sm-devices">
        {rows?.map((g) => {
          const name = device.name(g.user);
          return (
            <li key={g.key} className="sm-device is-new">
              <strong>{g.count} message{g.count === 1 ? "" : "s"}, said to be from {name}</strong>
              <p className="small">{WHY[g.reason]}</p>
              {g.fpr && <Fingerprint value={g.fpr} />}
              <div className="row">
                {(g.reason === "new_key" || g.reason === "refused_key") && <button type="button" className="btn btn-sm btn-primary" onClick={() => onOpen(g.user)}>Review the keys</button>}
                {g.reason === "unknown_sender" && g.fpr && (
                  <ConfirmButton label="Open anyway" disabled={busy} yesLabel="Open" question={`Only if ${name} confirmed this fingerprint to you. Open the messages?`}
                    onConfirm={async () => { await run(async () => { const r = await device.trustHeldSender(g.user, g.fpr!); onNote(r.received ? "The messages are now in the conversation." : "The messages could not be verified and were deleted unread."); }); }} />
                )}
                <ConfirmButton label="Delete unread" disabled={busy} yesLabel="Delete" question={`Delete everything kept aside from ${name}?`} onConfirm={async () => { await run(() => device.discardHeld(g.user)); }} />
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
