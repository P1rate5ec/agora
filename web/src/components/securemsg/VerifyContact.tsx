"use client";
import type { ContactView, SecureDevice } from "@/lib/securemsg/client";
import { formatDay } from "@/lib/format";
import { Glyph } from "@/components/Glyph";
import { ConfirmButton } from "@/components/Confirm";
import { SafetyCode } from "./SafetyCode";
import { Fingerprint, Problem, useAction } from "./bits";

export function SafetyNumber({ value }: { value: string }) {
  return <p className="sm-number" role="group" aria-label="Safety number">{value.split(" ").map((d, i) => <span key={i}>{d}</span>)}</p>;
}
export const COMPARE = "Open this conversation on both sides and read the digits to each other, in person or on a call where you know the voice. Do not send them in a chat: whoever could change the keys could change that too.";

export function TrustTag({ c }: { c: ContactView }) {
  if (c.status === "verified") return <span className="sm-ok"><Glyph k="trust" size="sm" /> Verified</span>;
  if (c.status === "changed") return <span className="sm-warn"><Glyph k="caution" size="sm" /> Keys changed</span>;
  if (c.status === "unverified") return <span>Not verified yet</span>;
  if (c.status === "no_devices") return <span>No device</span>;
  return null;
}

/** The safety number with one person, and what to do with it. */
export function VerifyContact({ device, c }: { device: SecureDevice; c: ContactView }) {
  const { busy, error, run } = useAction();
  if (c.status === "unknown") return <p className="muted small">Looking up keys…</p>;
  if (!c.devices.length && c.status !== "changed") return <p className="small muted">{c.name} has no device for secure messages.</p>;
  const fprs = c.devices.map((d) => d.fpr);
  return (
    <section className="stack" aria-label={`Verify ${c.name}`}>
      <div className="spread"><h3>{c.name}</h3><span className="small"><TrustTag c={c} /></span></div>
      {c.status !== "changed" && c.safety_number && (
        <>
          <p className="small muted">{COMPARE}</p>
          <SafetyNumber value={c.safety_number} />
          <SafetyCode value={c.safety_number} />
          <Problem error={error} />
          <div className="row">
            {c.status === "verified"
              ? <ConfirmButton label="Clear verification" danger={false} yesLabel="Clear" question={`Treat ${c.name} as not verified?`} onConfirm={async () => { await run(() => device.verify(c.user_id, null)); }} />
              : <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={() => void run(() => device.verify(c.user_id, fprs))}>The numbers match: mark verified</button>}
          </div>
        </>
      )}
      <details>
        <summary className="small">Devices you accept ({c.devices.length})</summary>
        <ul className="sm-devices">
          {c.devices.map((d) => <li key={d.fpr} className="sm-device"><Fingerprint value={d.fpr} /><span className="small muted">Known since {formatDay(d.first_seen)}{d.unusable ? ". This key has ended, so nothing is sent to it." : ""}</span></li>)}
        </ul>
      </details>
      {c.refused.length > 0 && (
        <p className="small">You are not using {c.refused.length === 1 ? "one device" : `${c.refused.length} devices`} of {c.name}.{" "}
          <button type="button" className="btn btn-sm btn-ghost" disabled={busy} onClick={() => void run(() => device.reconsider(c.user_id))}>Look again</button></p>
      )}
    </section>
  );
}
