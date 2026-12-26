"use client";
import { useEffect, useState, type FormEvent } from "react";
import Link from "next/link";
import { useAuth } from "@/lib/auth/AuthProvider";
import {
  exportIdentity, forgetWrappedIdentity, generateIdentity, importIdentity, KDF_ITERATIONS, loadOldIdentities, loadWrappedIdentity, MIN_PASSPHRASE,
  parseWrappedIdentity, rewrapIdentity, saveWrappedIdentity, toNonExtractable, type Identity, type WrappedIdentity,
} from "@/lib/vault/crypto";
import { ApiError } from "@/lib/api/http";
import type { VaultKey } from "@/lib/api/vault";
import { fingerprint, formatFingerprint } from "@/lib/vault/fingerprint";
import { isReauthRequired, myRegisteredKey, REAUTH_TEXT, registerKey, startReauth } from "@/lib/vault/keyChange";
import { ConfirmButton } from "@/components/Confirm";
import { Skeleton } from "@/components/kit";
import { BackupNudge } from "./BackupNudge";
import { ChangePassphrase } from "./ChangePassphrase";
import { chosenFile, downloadJson } from "./download";
import { CreateForm, RestoreForm, UnlockForm } from "./VaultKeyForms";

/** Shown with "Remove from this browser" (review R2): the key stays across sign-out unless the member removes it. */
export const REMOVE_KEY_QUESTION = "Remove your vault key from this browser? Only do this if you have it elsewhere (your key "
  + "backup file, another device or your recovery key): without it, entries locked to this key can never be opened again.";
const alsoEarlier = (n: number) => n === 0 ? "" : ` This also removes ${n === 1 ? "an earlier key" : `${n} earlier keys`} of yours kept here. `
  + `Entries still locked with ${n === 1 ? "it" : "them"} need that key too.`;

/** Set up, unlock, restore and register the member's vault key. Also the lock on the Grant Shelf. */
export function VaultKeyPanel({ identity, onIdentity }: { identity: Identity | null; onIdentity: (id: Identity | null) => void }) {
  const { session } = useAuth();
  const userId = session?.userId ?? "anon";
  const [stored, setStored] = useState<WrappedIdentity | null>(null);
  const [loadedFor, setLoadedFor] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [reauth, setReauth] = useState(false);
  // undefined: not known (loading, or the request failed); null: no key registered for this account
  const [registered, setRegistered] = useState<VaultKey | null | undefined>(undefined);
  const [ack, setAck] = useState(false);
  const [earlier, setEarlier] = useState(0);
  const [shortPass, setShortPass] = useState(false); // unlocked with a passphrase that would be refused today

  useEffect(() => {
    let live = true;
    loadOldIdentities(userId).then((o) => { if (live) setEarlier(o.length); }).catch(() => undefined);
    return () => { live = false; };
  }, [userId, stored]);

  useEffect(() => {
    let live = true;
    myRegisteredKey().then((r) => { if (live) setRegistered(r.key); }).catch(() => { if (live) setRegistered(undefined); });
    return () => { live = false; };
  }, [userId]);

  // The wrapped key lives in IndexedDB (sealed with this device's non-extractable key); older localStorage copies
  // are migrated and deleted by loadWrappedIdentity.
  useEffect(() => {
    let live = true;
    loadWrappedIdentity(userId)
      .then((w) => { if (live) setStored(w); })
      .catch((e: unknown) => { if (live) setErr(e instanceof Error ? e.message : "Could not read the stored key"); })
      .finally(() => { if (live) setLoadedFor(userId); });
    return () => { live = false; };
  }, [userId]);

  async function guard(fn: () => Promise<void>) {
    setBusy(true);
    setErr(null);
    setReauth(false);
    try {
      await fn();
    } catch (e) {
      if (isReauthRequired(e)) setReauth(true);
      else setErr(e instanceof Error ? e.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  }

  function create(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    const p1 = String(fd.get("pass1") ?? "");
    if (p1 !== String(fd.get("pass2") ?? "")) { setErr("The two passphrases are not the same"); return; }
    void guard(async () => {
      // Always asked again: a key made on another device since this page loaded must not be replaced silently.
      const current = (await myRegisteredKey()).key;
      setRegistered(current);
      if (current && !ack) throw new Error("You already have a vault key. Read the note above, then tick the box if you want to replace it.");
      if (registered === undefined) {  // the first look-up failed or is slow: never risk replacing a key unasked
        const known = (await myRegisteredKey()).key;
        setRegistered(known);
        if (known) throw new Error("You already have a vault key. Read the note above before you replace it.");
      }
      const fresh = await generateIdentity();
      const w = await exportIdentity(fresh, p1);
      const id = await toNonExtractable(fresh);
      // Saved here first: if the connection drops while registering, the key is not lost. Taken back only when the
      // server clearly refused. A replacement needs the old key's fingerprint and a fresh sign-in, and is announced.
      const undo = await saveWrappedIdentity(userId, w);
      try {
        await registerKey(id.publicKeyB64, current);
        setRegistered({ ...(current ?? { user_id: "", alg: "" }), public_key: id.publicKeyB64 });
      } catch (x) {
        if (x instanceof ApiError && x.status >= 400 && x.status < 500) {
          await undo();
          throw x;
        }
        setErr("Your key is saved in this browser, but Agora could not be reached to register it. Try again below.");
      }
      setStored(w);
      setAck(false);
      onIdentity(id);
    });
  }
  function unlock(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const pass = String(new FormData(e.currentTarget).get("pass") ?? "");
    void guard(async () => {
      const id = await importIdentity(stored!, pass);
      setShortPass(pass.length < MIN_PASSPHRASE);
      if (stored!.iterations < KDF_ITERATIONS && pass.length >= MIN_PASSPHRASE) {
        // Saved by an older version: the same passphrase, now with as many rounds as a new key gets. If that fails, the old copy still works.
        try {
          const w = await rewrapIdentity(stored!, pass, pass);
          await saveWrappedIdentity(userId, w);
          setStored(w);
        } catch { /* tried again at the next unlock */ }
      }
      onIdentity(id);
    });
  }
  function restore(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    const file = chosenFile(e.currentTarget, "file");
    const pass = String(fd.get("pass") ?? "");
    void guard(async () => {
      if (!file) throw new Error("Choose your key backup file");
      const w = parseWrappedIdentity(await file.text());
      const id = await importIdentity(w, pass);
      await saveWrappedIdentity(userId, w);
      setStored(w);
      onIdentity(id);
    });
  }
  function registerThis() {
    if (!identity) return;
    // Same rule as creating a key (review R9): replacing the account's key needs the acknowledgement tick.
    if (registered && !ack) { setErr("Tick the box to confirm you want to replace your vault key"); return; }
    void guard(async () => {
      await registerKey(identity.publicKeyB64, registered ?? null);
      setRegistered({ ...(registered ?? { user_id: "", alg: "" }), public_key: identity.publicKeyB64 });
      setAck(false);
    });
  }
  // The passphrase-protected key stays in this browser across sign-out (only this account can use it, with its
  // passphrase); the member can remove it here, and deleting the account removes it.
  const removeBox = stored && (
    <div className="row small">
      <span className="muted">Your key stays in this browser when you sign out.</span>
      <ConfirmButton label="Remove from this browser" danger={false} className="btn-sm btn-ghost" question={REMOVE_KEY_QUESTION + alsoEarlier(earlier)} yesLabel="Remove key"
        onConfirm={async () => {
          await forgetWrappedIdentity(userId);
          setStored(null);
          onIdentity(null);
        }} />
    </div>
  );
  const problems = (
    <>
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      {reauth && (
        <div role="alert" className="alert alert-error stack">
          <span>{REAUTH_TEXT}</span>
          <div><button type="button" className="btn btn-sm" onClick={() => void startReauth()}>Sign in again</button></div>
        </div>
      )}
    </>
  );

  if (identity) {
    const mismatch = registered != null && registered.public_key !== identity.publicKeyB64;
    return (
      <section className="card stack" aria-label="Vault key">
        <div className="spread">
          <h2>Your vault key is unlocked</h2>
          <button type="button" className="btn btn-sm" onClick={() => onIdentity(null)}>Lock</button>
        </div>
        {problems}
        {registered === null && (
          <div role="alert" className="alert alert-warning stack">
            <span>This key is not registered with your account yet, so nobody can share with you.</span>
            <div><button type="button" className="btn btn-sm" disabled={busy} onClick={registerThis}>Register this browser&apos;s key</button></div>
          </div>
        )}
        {mismatch && registered && (
          <div role="alert" className="alert alert-error stack">
            <strong>Your account uses a different vault key</strong>
            <span className="small">Its fingerprint starts <code>{formatFingerprint(fingerprint(registered.public_key), 4)}</code>. New shares to you are locked to that
              key, not to this browser&apos;s. If you did not set up the vault on another device, someone else may have: change your password and sign out your other
              sessions.</span>
            <label className="check small">
              <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} /> <span>Replace my registered vault key with this browser&apos;s key</span>
            </label>
            <div><button type="button" className="btn btn-sm" disabled={busy || !ack} onClick={registerThis}>Register this browser&apos;s key</button></div>
          </div>
        )}
        {!mismatch && <BackupNudge publicKey={identity.publicKeyB64} />}
        {shortPass && stored && (
          <div role="note" className="alert alert-warning stack">
            <span><strong>Your passphrase is short.</strong> Anyone who copies the key from this browser could guess it. Choose one with at least {MIN_PASSPHRASE} characters.</span>
            <ChangePassphrase userId={userId} stored={stored} onStored={(w) => { setStored(w); setShortPass(false); }} />
          </div>
        )}
        <details>
          <summary>Key and backups</summary>
          <div className="stack" style={{ marginTop: 8 }}>
            <p className="small muted">Your key fingerprint. Connections can compare it with you before they share something with you.</p>
            <p><code aria-label="Your vault key fingerprint" style={{ overflowWrap: "anywhere" }}>{formatFingerprint(fingerprint(identity.publicKeyB64))}</code></p>
            <div className="row">
              {stored && <button type="button" className="btn btn-sm" onClick={() => downloadJson("agora-vault-key.json", stored)}>Download key backup</button>}
              <Link className="btn btn-sm" href="/settings/account#vault-recovery">Recovery options</Link>
            </div>
            {stored && !shortPass && <details><summary className="small">Change passphrase</summary><ChangePassphrase userId={userId} stored={stored} onStored={setStored} /></details>}
            {removeBox}
          </div>
        </details>
      </section>
    );
  }
  if (loadedFor !== userId) return <section className="card" aria-label="Vault key" aria-busy="true"><Skeleton variant="field" count={1} label="Loading your key" /></section>;
  return (
    <section className="card stack" aria-label="Vault key">
      {problems}
      {stored ? <UnlockForm onSubmit={unlock} busy={busy} />
        : <CreateForm onSubmit={create} busy={busy} registered={registered} ack={ack} onAck={setAck} />}
      <RestoreForm onSubmit={restore} busy={busy} />
      {stored && <p className="small muted">Forgot your passphrase? <Link href="/settings/account#vault-recovery">Use your recovery key or trusted contacts</Link>.</p>}
      {removeBox}
    </section>
  );
}
