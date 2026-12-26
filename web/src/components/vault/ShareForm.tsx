"use client";
import { useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { requests, vault } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { formatAbsolute } from "@/lib/format";
import { wrapKey, type Envelope } from "@/lib/vault/crypto";
import { markCode } from "@/lib/vault/entries";
import { StatusTag } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { ErrorState, Select } from "@/components/kit";
import { KeyCheck, type KeyState } from "./KeyCheck";
import { outcomeUnknown } from "./recoveryShared";

export const EXPIRY_OPTIONS = [{ value: "24", label: "24 hours" }, { value: "72", label: "3 days" }, { value: "168", label: "7 days" }, { value: "720", label: "30 days" }];
const STATES: Record<string, string> = { active: "Can open it", expired: "Ended", revoked: "Stopped", unavailable: "Not available to them" };

/** Choose a connection, check whose key it is, share for a limited time; below, who has it now. */
export function ShareForm({ entryId, entryKey, myPublicKey, savesCopy, onChanged }: {
  entryId: string; entryKey: Uint8Array<ArrayBuffer>; myPublicKey: string;
  /** A file type a browser cannot show, so the recipient has to save it. */
  savesCopy: boolean;
  onChanged: () => void;
}) {
  const conns = useApi(() => requests.connections(), []);
  const shares = useApi(() => vault.shares(entryId), [entryId]);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [picked, setPicked] = useState("");
  const [keyState, setKeyState] = useState<KeyState | null>(null);
  const [ack, setAck] = useState(false);
  /** Locked once and sent again unchanged after a lost answer: Agora then knows it for the same share. */
  const sent = useRef<{ what: string; key: Envelope } | null>(null);
  const recipient = picked || conns.data?.[0]?.user_id || "";
  const name = conns.data?.find((c) => c.user_id === recipient)?.display_name ?? "this connection";
  const hasIt = shares.data?.find((s) => s.recipient_id === recipient && s.state === "active");

  async function share(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const hours = Number(new FormData(e.currentTarget).get("hours"));
    if (!keyState || keyState.inconsistent || (keyState.needsAck && !ack)) return;
    setBusy(true);
    setErr(null);
    setMsg(null);
    try {
      // locked to exactly the key whose safety number is shown above; the server refuses if it changed meanwhile
      const what = [recipient, keyState.publicKey, hours].join("|");
      if (sent.current?.what !== what) sent.current = { what, key: await wrapKey(entryKey, keyState.publicKey) };
      const s = await vault.share(entryId, recipient, sent.current.key, hours,
        { recipient_fingerprint: keyState.fingerprint, acknowledge_key_change: keyState.needsAck && ack });
      sent.current = null;
      setMsg(`${name} can open it until ${formatAbsolute(s.expires_at)}. They were told that something was shared, not what.`);
      shares.reload();
      onChanged();
    } catch (x) {
      if (outcomeUnknown(x)) {
        setErr(`Agora did not answer, so ${name} may have it already. Look at the list below, or share again: that does it only once.`);
        shares.reload();
        onChanged();
      } else setErr(x instanceof Error ? x.message : "Could not share");
    } finally {
      setBusy(false);
    }
  }
  async function stop(id: string) {
    setErr(null);
    try {
      await vault.revoke(id);
      shares.reload();
      onChanged();
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Could not stop sharing");
    }
  }

  return (
    <div className="stack">
      {conns.error ? <ErrorState message={conns.error} onRetry={conns.reload} compact />
        : conns.data?.length === 0 ? <p className="small">You can share with your connections, and you have none yet. <Link href="/discover">Find people</Link>.</p>
        : conns.data && (
          <form onSubmit={share} className="stack" aria-label="Share this entry">
            <div className="field">
              <label htmlFor={`sh-${entryId}`}>Share with</label>
              <Select id={`sh-${entryId}`} name="recipient" value={recipient} onChange={(v) => { setPicked(v); setAck(false); setKeyState(null); setMsg(null); }}
                options={conns.data.map((c) => ({ value: c.user_id, label: c.display_name }))} />
            </div>
            <KeyCheck userId={recipient} name={name} myPublicKey={myPublicKey} onState={setKeyState} />
            {keyState?.needsAck && (
              <label className="check small">
                <input type="checkbox" checked={ack} onChange={(ev) => setAck(ev.target.checked)} /> <span>I compared the safety number with {name}; share with their new key</span>
              </label>
            )}
            <div className="field">
              <label htmlFor={`hr-${entryId}`}>For how long</label>
              <Select id={`hr-${entryId}`} name="hours" defaultValue="72" options={[...EXPIRY_OPTIONS, { value: "2160", label: "90 days (longest)" }]} />
            </div>
            <p className="small muted">{savesCopy
              ? `This type of file cannot be shown inside Agora, so ${name} will save a copy and keep it.`
              : `${name} can view it here, marked with their name. That discourages copying; it cannot prevent a screenshot.`}{" "}
              You can stop sharing at any time, but not take back what was already seen.</p>
            {hasIt && <p className="small">{name} already has it. Sharing again replaces that with the new time limit.</p>}
            <div><button className="btn btn-sm btn-primary" disabled={busy || !keyState || keyState.inconsistent || (keyState.needsAck && !ack)}>{busy ? "Sharing…" : `Share with ${name}`}</button></div>
          </form>
        )}
      {msg && <p role="status" className="alert">{msg}</p>}
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      {!!shares.data?.length && (
        <div className="stack">
          <h4>Who has it</h4>
          <ul className="vault-rows">
            {shares.data.map((s) => (
              <li key={s.id} className="spread small">
                <span className="stack" style={{ gap: 2 }}>
                  <span><Link href={`/profile/${encodeURIComponent(s.recipient_id)}`}>{s.recipient_name || "A former connection"}</Link>{" "}
                    <StatusTag status={s.state} label={STATES[s.state] ?? s.state} /></span>
                  <span className="muted">{s.state === "revoked" && s.revoked_at ? `Stopped ${formatAbsolute(s.revoked_at)}` : `Until ${formatAbsolute(s.expires_at)}`}
                    {s.views !== undefined && ` · ${s.views === 0 ? "not opened" : s.views === 1 ? "opened once" : `opened ${s.views} times`}`} · code {markCode(s.watermark_id)}</span>
                  {s.recipient_key_changed && s.state === "active" && <span>They have a new vault key since. Share again if they cannot open it.</span>}
                </span>
                {s.state === "active" && <ConfirmButton label="Stop sharing" yesLabel="Stop" question={`Stop sharing with ${s.recipient_name || "them"}?`} onConfirm={() => stop(s.id)} />}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
