"use client";
import { Select } from "@/components/kit/Select";
import { useEffect, useState, type FormEvent } from "react";
import { ConfirmButton } from "@/components/Confirm";
import { requests, type Connection } from "@/lib/api/requests";
import { ApiError } from "@/lib/api/http";
import { vaultBackup, type RecoveryContacts, type StoredBackup } from "@/lib/api/vaultbackup";
import { keyCheck, makeShareEnvelopes, parseRecoveryKey } from "@/lib/crypto/recovery";
import { defaultThreshold } from "@/lib/crypto/shamir";
import { loadWrappedIdentity } from "@/lib/vault/crypto";
import { isReauthRequired, myRegisteredKey } from "@/lib/vault/keyChange";
import { KeyCheck, type KeyState } from "./KeyCheck";
import { Feedback, SignInAgain, useAction } from "./recoveryShared";

const MIN = 3;
const MAX = 5;

/**
 * Choose 3 to 5 connections. The recovery key is split here (Shamir) and each share is encrypted to that contact's
 * vault key before upload; no single contact (and not Agora) can rebuild the key.
 */
export function TrustedContacts({ backup, recoveryKey, userId, memberId }: { backup: StoredBackup | null; recoveryKey: Uint8Array | null; userId: string; memberId: string }) {
  const { busy, err, note, run } = useAction();
  const [reauth, setReauth] = useState(false);
  /** Like run, but a refusal because the sign-in is old becomes a button instead of an error. */
  const guarded = (fn: () => Promise<string | void>) => run(async () => {
    setReauth(false);
    try { return await fn(); } catch (e) { if (!isReauthRequired(e)) throw e; setReauth(true); }
  });
  const [current, setCurrent] = useState<RecoveryContacts | null>(null);
  const [connections, setConnections] = useState<Connection[] | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const [threshold, setThreshold] = useState<number | null>(null);
  const [editing, setEditing] = useState(false);
  const [myKey, setMyKey] = useState<string | null>(null);
  const [checks, setChecks] = useState<Record<string, KeyState | null>>({});
  const [acks, setAcks] = useState<Record<string, boolean>>({});
  const [round, setRound] = useState(0); // counts up to look at every key again

  useEffect(() => {
    let live = true;
    vaultBackup.getContacts().then((c) => { if (live) setCurrent(c); }).catch(() => { if (live) setCurrent(null); });
    requests.connections().then((c) => { if (live) setConnections(c); }).catch(() => { if (live) setConnections([]); });
    // The key in this browser if there is one: the server cannot have swapped that.
    loadWrappedIdentity(userId).then(async (w) => w?.public_key ?? (await myRegisteredKey()).key?.public_key ?? null)
      .then((k) => { if (live) setMyKey(k); }).catch(() => undefined);
    return () => { live = false; };
  }, [backup?.key_check, userId]);

  if (!backup) return <p className="small muted">Set up a recovery key first; trusted contacts each hold a piece of it.</p>;
  const t = threshold ?? defaultThreshold(Math.max(picked.length, MIN));

  function toggle(id: string) {
    setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : p.length >= MAX ? p : [...p, id]));
    setThreshold(null);
    setChecks((c) => ({ ...c, [id]: null }));
    setAcks((a) => ({ ...a, [id]: false }));
  }
  const ready = (id: string) => { const k = checks[id]; return !!k && !k.inconsistent && (!k.needsAck || !!acks[id]); };

  function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const typed = String(new FormData(e.currentTarget).get("rkey") ?? "");
    void guarded(async () => {
      if (picked.length < MIN) throw new Error(`Choose at least ${MIN} people`);
      const key = recoveryKey ?? (await parseRecoveryKey(typed));
      if ((await keyCheck(key)) !== backup!.key_check) throw new Error("That recovery key does not match your backup");
      if (!picked.every(ready)) throw new Error("Look at the keys of the people you chose first");
      // Locked to exactly the keys whose safety numbers are shown; the server refuses if one changed meanwhile.
      const pieces = await makeShareEnvelopes(key, memberId, t, picked.map((id) => ({ id, publicKeyB64: checks[id]!.publicKey })));
      try {
        setCurrent(await vaultBackup.putContacts(t, pieces.map((p) => ({ ...p, acknowledge_key_change: checks[p.contact_id]!.needsAck && !!acks[p.contact_id] }))));
      } catch (ex) {
        if (ex instanceof ApiError && ex.status === 409) { setChecks({}); setAcks({}); setRound((n) => n + 1); }
        throw ex;
      }
      setEditing(false);
      setPicked([]);
      return "Trusted contacts saved. We let them know.";
    });
  }

  const lost = (current?.contacts ?? []).filter((c) => c.can_help === false);
  const [newKey, gone] = [lost.filter((c) => c.key_changed), lost.filter((c) => !c.key_changed)];
  const names = (list: typeof lost) => list.map((c) => c.display_name || "A former member").join(", ");
  const has = current && current.contacts.length > 0;
  return (
    <div className="stack">
      <Feedback err={err} note={note} />
      {(reauth || (current?.can_change === false && !recoveryKey && (editing || picked.length > 0))) // said before the work, not after it
        && <SignInAgain>For your safety, changing your trusted contacts needs a fresh sign-in. Sign in again, then come back here.</SignInAgain>}
      {has && !editing ? (
        <>
          <p className="small">
            Any {current!.threshold} of these {current!.contacts.length} people can help you get back in:{" "}
            {current!.contacts.map((c) => c.display_name || "a former member").join(", ")}.
          </p>
          {lost.length > 0 && (
            <p role="note" className="alert alert-warning">
              {gone.length > 0 && <>{names(gone)} can no longer help, because you are not connected any more. </>}
              {newKey.length > 0 && <>{names(newKey)} can no longer help, because their vault key changed since: the piece they hold was made for the old one. </>}
              {current!.contacts.length - lost.length < (current!.threshold ?? 0) ? " Too few are left to get you back in. Choose your contacts again now." : " Choose your contacts again soon."}</p>
          )}
          {!current!.matches_backup && <p className="alert alert-warning">These shares belong to an older recovery key. Choose your contacts again.</p>}
          <div className="row">
            <button type="button" className="btn btn-sm" onClick={() => setEditing(true)}>Change trusted contacts</button>
            <ConfirmButton label="Remove trusted contacts" question="Remove all trusted contacts?" yesLabel="Remove"
              onConfirm={() => guarded(async () => { await vaultBackup.deleteContacts(); setCurrent(null); return "Trusted contacts removed."; })} />
          </div>
        </>
      ) : (
        <form onSubmit={save} className="stack" aria-label="Choose trusted contacts">
          <p className="small muted">Pick {MIN} to {MAX} connections you trust and can reach by phone or in person. Each gets one
            encrypted piece of your recovery key. Fewer than the number you choose below learn nothing.</p>
          {connections === null ? <p className="small muted">Loading your connections…</p> : connections.length < MIN ? (
            <p className="small">You need at least {MIN} connections to use trusted contacts.</p>
          ) : (
            <fieldset className="stack">
              <legend className="small">Trusted contacts ({picked.length} of {MAX} chosen)</legend>
              {connections.map((c) => (
                <label key={c.user_id} className="check">
                  <input type="checkbox" checked={picked.includes(c.user_id)} onChange={() => toggle(c.user_id)}
                    disabled={!picked.includes(c.user_id) && picked.length >= MAX} />
                  {c.display_name}
                </label>
              ))}
            </fieldset>
          )}
          {myKey && picked.map((id) => {
            const name = connections?.find((c) => c.user_id === id)?.display_name ?? "this person";
            return (
              <div key={`${id}:${round}`} className="stack">
                <KeyCheck userId={id} name={name} myPublicKey={myKey} purpose="recovery" onState={(s) => setChecks((c) => ({ ...c, [id]: s }))} />
                {checks[id]?.needsAck && (
                  <label className="check small">
                    <input type="checkbox" checked={!!acks[id]} onChange={(e) => setAcks((a) => ({ ...a, [id]: e.target.checked }))} />{" "}
                    <span>I compared the safety number with {name}; give them a piece with their new key</span>
                  </label>
                )}
              </div>
            );
          })}
          {picked.length >= MIN && (
            <div className="field">
              <label htmlFor="vr-threshold">How many must approve</label>
              <Select id="vr-threshold" value={String(t)} onChange={(v) => setThreshold(Number(v))} options={Array.from({ length: picked.length - 1 }, (_, i) => i + 2).map((n) => ({ value: String(n), label: <>{n} of {picked.length}</> }))} />
            </div>
          )}
          {!recoveryKey && (
            <div className="field">
              <label htmlFor="vr-rkey">Your recovery key</label>
              <input id="vr-rkey" name="rkey" required autoComplete="off" spellCheck={false} />
              <span className="small muted">It is split on this device and never sent to Agora.</span>
            </div>
          )}
          <div className="row">
            <button className="btn btn-primary" disabled={busy || picked.length < MIN || !picked.every(ready)}>{busy ? "Saving…" : "Save trusted contacts"}</button>
            {has && <button type="button" className="btn btn-ghost" onClick={() => setEditing(false)}>Cancel</button>}
          </div>
        </form>
      )}
    </div>
  );
}
