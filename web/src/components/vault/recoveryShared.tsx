"use client";
import { useCallback, useState } from "react";
import { ApiError } from "@/lib/api/http";
import { isReauthRequired, myRegisteredKey, registerKey, startReauth } from "@/lib/vault/keyChange";
import { exportIdentity, keepOldIdentity, MIN_PASSPHRASE, saveWrappedIdentity } from "@/lib/vault/crypto";
import { identityFromBundle, type RecoveryBundle } from "@/lib/crypto/recovery";

/** busy/error/notice state around an async action. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const run = useCallback(async (fn: () => Promise<string | void>) => {
    setBusy(true);
    setErr(null);
    setNote(null);
    try {
      const out = await fn();
      if (out) setNote(out);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  }, []);
  return { busy, err, note, run, setErr };
}

export function Feedback({ err, note }: { err: string | null; note: string | null }) {
  return (
    <>
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      {note && <p role="status" className="alert">{note}</p>}
    </>
  );
}

/** No answer, or a broken one: what was sent may have been done all the same. A refusal (4xx) says that it was not. */
export const outcomeUnknown = (e: unknown) => !(e instanceof ApiError) || e.status === 0 || e.status >= 500;
export const isNotFound = (e: unknown) => e instanceof ApiError && e.status === 404;

/** Two "new passphrase" fields; returns the passphrase or throws. */
export function readNewPassphrase(fd: FormData): string {
  const p1 = String(fd.get("newpass1") ?? "");
  if (p1.length < MIN_PASSPHRASE) throw new Error(`Use a passphrase of at least ${MIN_PASSPHRASE} characters`);
  if (p1 !== String(fd.get("newpass2") ?? "")) throw new Error("Passphrases do not match");
  return p1;
}

export function NewPassphraseFields({ idPrefix }: { idPrefix: string }) {
  return (
    <>
      <div className="field">
        <label htmlFor={`${idPrefix}-p1`}>New passphrase for this device ({MIN_PASSPHRASE}+ characters)</label>
        <input id={`${idPrefix}-p1`} name="newpass1" type="password" minLength={MIN_PASSPHRASE} required autoComplete="new-password" />
      </div>
      <div className="field">
        <label htmlFor={`${idPrefix}-p2`}>Repeat new passphrase</label>
        <input id={`${idPrefix}-p2`} name="newpass2" type="password" minLength={MIN_PASSPHRASE} required autoComplete="new-password" />
      </div>
    </>
  );
}

/** Something changed that needs a fresh sign-in: say so and offer it. */
export function SignInAgain({ children }: { children: string }) {
  return (
    <div role="alert" className="alert alert-error stack">
      <span>{children}</span>
      <div><button type="button" className="btn btn-sm" onClick={() => void startReauth()}>Sign in again</button></div>
    </div>
  );
}

/** The recovery key belonged to a vault key the member had before: that key goes beside the current one, and is not
 * registered in its place. */
export async function storeEarlierIdentity(userId: string, bundle: RecoveryBundle, passphrase: string, iterations?: number): Promise<string> {
  await keepOldIdentity(userId, await exportIdentity(await identityFromBundle(bundle), passphrase, iterations));
  return "This recovery key belongs to an earlier vault key of yours. That key is back in this browser. Open the vault with your current key: "
    + "it then asks for the passphrase you just chose, to open the entries locked with the earlier one.";
}

/** Put a recovered identity key back on this device, in the same storage the vault uses. */
export async function storeRecoveredIdentity(userId: string, bundle: RecoveryBundle, passphrase: string, iterations?: number): Promise<string> {
  const id = await identityFromBundle(bundle);
  const w = await exportIdentity(id, passphrase, iterations);
  await saveWrappedIdentity(userId, w);
  const { key: registered } = await myRegisteredKey();
  if (registered?.public_key !== id.publicKeyB64) {
    // A different key is registered: replacing it needs its fingerprint and a fresh sign-in, and it is announced
    // to the member and their connections (audit H8).
    try {
      await registerKey(id.publicKeyB64, registered);
    } catch (e) {
      if (!isReauthRequired(e)) throw e;
      return "Vault key restored on this device, but it is not registered yet: replacing your registered key needs a fresh sign-in. Sign in again, open the vault, unlock it with your new passphrase and choose \"Register this browser's key\".";
    }
    return "Vault key restored on this device and registered again. Entries made with a newer key on another device cannot be opened with it. Open the vault and unlock it with your new passphrase.";
  }
  return "Vault key restored on this device. Open the vault and unlock it with your new passphrase.";
}
