"use client";
import { useCallback, useEffect, useState } from "react";
import type { SecureDevice } from "@/lib/securemsg/client";
import { formatDay } from "@/lib/format";
import { AskButton, ConfirmButton } from "@/components/Confirm";
import { Glyph } from "@/components/Glyph";
import { Skeleton } from "@/components/kit";
import { Fingerprint, PaneHead, Problem, useAction, useDevice } from "./bits";

type Row = Awaited<ReturnType<SecureDevice["myDevices"]>>[number];
export const needsYou = (d: Row): boolean => d.trust === "new" || (d.trust === "pending" && !d.approved_by_device_id);

/** Every device that can read this member's secure messages: names, dates, fingerprints, approve and remove. */
export function DevicesPanel({ device, onBack, onNote, onRemovedThis }: { device: SecureDevice; onBack: () => void; onNote: (t: string) => void; onRemovedThis: () => void }) {
  useDevice(device);
  const [rows, setRows] = useState<Row[] | null>(null);
  const { busy, error, run, setError } = useAction();
  const load = useCallback(() => device.myDevices().then(setRows, setError), [device, setError]);
  // eslint-disable-next-line react-hooks/exhaustive-deps -- once per opened panel; actions reload by themselves
  useEffect(() => { void load(); }, [device]);
  const act = async (fn: () => Promise<unknown>, note?: string) => { if (await run(fn)) { if (note) onNote(note); await load(); } };
  return (
    <section className="stack" aria-label="My devices">
      <PaneHead title="My devices" onBack={onBack} />
      <p className="small muted">Each of these can read messages sent to you. If you do not recognise one, remove it, then sign out everywhere in Settings.</p>
      {device.ownAlarm && (
        <div className="sm-review is-strong" role="alert">
          <h3><Glyph k="danger" /> Something is wrong with the record of your devices</h3>
          <p>Agora&rsquo;s list of changes to your devices no longer matches what this browser saw before. That should never happen by itself. Check that every device below is yours, and compare safety numbers with the people you write to before you share anything sensitive.</p>
          <div className="row"><ConfirmButton label="I have checked" danger={false} disabled={busy} yesLabel="Go on" question="Continue with the list as it is now?" onConfirm={() => act(() => device.dismissOwnAlarm())} /></div>
        </div>
      )}
      <Problem error={error} />
      {!rows ? !error && <Skeleton variant="card" count={2} label="Loading devices" /> : (
        <ul className="sm-devices">
          {rows.map((d) => {
            const name = d.name || "Unnamed device";
            return (
              <li key={d.device_id} className={`sm-device${needsYou(d) ? " is-new" : ""}`}>
                <div className="spread"><strong>{name}</strong><span className="tag">{d.trust === "this" ? "This browser" : d.trust === "trusted" ? "Accepted" : d.trust === "refused" ? "Not accepted here" : d.trust === "pending" ? "Waiting for you" : "New to this browser"}</span></div>
                <span className="small muted">Added {formatDay(d.created_at)}{d.last_used ? ` · last used ${formatDay(d.last_used)}` : ""}</span>
                <Fingerprint value={d.fingerprint} label={`Fingerprint of ${name}`} />
                {d.recovery_ready_at && d.trust === "pending" && <p role="alert" className="alert alert-error"><Glyph k="danger" size="sm" /> This device is about to replace all your others on {formatDay(d.recovery_ready_at)}. If this is not you, remove it now and sign out everywhere.</p>}
                {d.trust === "pending" && <p className="small">Approve only if your other device shows exactly this fingerprint. It will get new messages from then on, not older ones.</p>}
                {d.trust === "new" && <p className="small">This device is active on your account, but this browser does not know it. If its own screen shows this fingerprint, accept it; what you write here is then copied to it.</p>}
                <div className="row">
                  {d.trust === "pending" && <ConfirmButton label="Approve" danger={false} disabled={busy} yesLabel="They match" question="Is the fingerprint the same on both screens?" onConfirm={() => act(() => device.approve(d), `${name} can now read your new messages.`)} />}
                  {d.trust === "new" && <ConfirmButton label="Accept" danger={false} disabled={busy} yesLabel="It is mine" question="Is this device yours, with the same fingerprint?" onConfirm={() => act(() => device.acceptOwnDevice(d.fingerprint))} />}
                  {d.trust === "new" && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void act(() => device.refuse(device.userId, [d.fingerprint]))}>Do not use it</button>}
                  {d.trust === "refused" && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void act(() => device.reconsider(device.userId))}>Look again</button>}
                  <AskButton label="Rename" prompt="New name" submitLabel="Save" required className="btn-sm btn-ghost" onSubmit={(t) => act(() => device.rename(d.device_id, t.slice(0, 40)))} />
                  {d.trust === "this"
                    ? <ConfirmButton label="Remove" disabled={busy} yesLabel="Remove" question="Remove this browser from your devices and delete its keys and messages? Make a backup first if you want to keep them." onConfirm={async () => { if (await run(() => device.revoke(d.device_id))) onRemovedThis(); }} />
                    : <ConfirmButton label="Remove" disabled={busy} yesLabel="Remove" question={`Remove ${name}? It stops getting messages. What it already has stays on it.`} onConfirm={() => act(() => device.revoke(d.device_id), `${name} was removed.`)} />}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
