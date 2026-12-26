"use client";
import { useEffect, useState } from "react";
import type { OwnDevice } from "@/lib/api/securemsg";
import type { SecureDevice } from "@/lib/securemsg/client";
import { formatAbsolute } from "@/lib/format";
import { Glyph } from "@/components/Glyph";
import { ConfirmButton } from "@/components/Confirm";
import { Fingerprint, Problem, useAction } from "./bits";

/** This browser made its keys, but another device of the member must say yes first (or the member starts over). */
export function PendingDevice({ device, waitHours, onLock, onRemoved }: { device: SecureDevice; waitHours: number; onLock: () => void; onRemoved: () => void }) {
  const [me, setMe] = useState<OwnDevice | null>(null);
  const [now, setNow] = useState(0);
  const { busy, error, run } = useAction();
  useEffect(() => {
    let alive = true;
    // Becoming active (or removed) shows through device.state; the page switches screens by itself.
    const look = () => device.myDevices().then((l) => { if (alive) { setMe(l.find((d) => d.device_id === device.deviceId) ?? null); setNow(Date.now()); } }).catch(() => undefined);
    void look();
    const t = setInterval(look, 5000);
    return () => { alive = false; clearInterval(t); };
  }, [device]);
  const ready = me?.recovery_ready_at ? Date.parse(me.recovery_ready_at) : null;
  return (
    <section className="card stack sm-card" aria-label="Approve this device">
      <h2><Glyph k="wait" /> One more step: approve this device</h2>
      <p>You already use secure messages somewhere else. Until you approve this browser there, it gets no messages. That way nobody can quietly add a device to your account.</p>
      <ol className="sm-steps">
        <li>On your other device, open Secure messages, then <strong>My devices</strong>.</li>
        <li>Check that it shows this fingerprint, then choose <strong>Approve</strong>.</li>
      </ol>
      <Fingerprint value={device.state.fpr} label="Fingerprint of this device" />
      <p className="small muted" role="status">Waiting… this page moves on by itself.</p>
      <Problem error={error} />
      {ready !== null ? (
        <div className="sm-section">
          <h3>Starting over</h3>
          {ready > now ? <p>This device takes over on <strong>{formatAbsolute(ready)}</strong>. Come back then. If one of your other devices turns up, you can still approve it there.</p>
            : <><p>The waiting time is over. Your other devices will be removed, and the people you write to will be told that your keys changed.</p>
              <div><button type="button" className="btn btn-primary" disabled={busy} onClick={() => void run(async () => { await device.finishRecovery(); await device.myDevices(); })}>{busy ? "Working…" : "Use this device now"}</button></div></>}
        </div>
      ) : (
        <details>
          <summary>I no longer have my other devices</summary>
          <div className="stack">
            <p className="small">If you have a backup, remove this device and restore the backup instead: it is quicker and keeps your messages.
              Otherwise this device can take over after {waitHours} hours. The wait gives you time to stop it if someone else did this. Older messages do not come back.</p>
            <div><ConfirmButton label="Start over with this device" danger={false} yesLabel="Start" disabled={busy} question={`Take over after ${waitHours} hours? Your other devices will be removed then.`}
              onConfirm={async () => { await run(async () => setMe(await device.recover())); }} /></div>
          </div>
        </details>
      )}
      <div className="row">
        <button type="button" className="btn btn-sm" onClick={onLock}>Lock</button>
        <ConfirmButton label="Remove this device" yesLabel="Remove" question="Remove this device and its keys from this browser?" onConfirm={async () => { if (await run(() => device.revoke(device.deviceId))) onRemoved(); }} />
      </div>
    </section>
  );
}
