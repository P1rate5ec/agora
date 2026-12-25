"use client";
import type { FormEvent } from "react";
import Link from "next/link";
import type { VaultKey } from "@/lib/api/vault";
import { MIN_PASSPHRASE } from "@/lib/vault/crypto";
import { fingerprint, formatFingerprint } from "@/lib/vault/fingerprint";

type Submit = (e: FormEvent<HTMLFormElement>) => void;

export function UnlockForm({ onSubmit, busy }: { onSubmit: Submit; busy: boolean }) {
  return (
    <form onSubmit={onSubmit} className="stack" aria-label="Unlock vault">
      <h2>Unlock your vault</h2>
      <div className="field">
        <label htmlFor="vault-pass">Passphrase</label>
        <input id="vault-pass" name="pass" type="password" required autoComplete="current-password" />
      </div>
      <div><button className="btn btn-primary" disabled={busy}>{busy ? "Unlocking…" : "Unlock"}</button></div>
    </form>
  );
}

/** First key, or a replacement (`registered` = the key this account has now): that one needs an explicit tick. */
export function CreateForm({ onSubmit, busy, registered, ack, onAck }: {
  onSubmit: Submit; busy: boolean; registered: VaultKey | null | undefined; ack: boolean; onAck: (v: boolean) => void;
}) {
  return (
    <form onSubmit={onSubmit} className="stack" aria-label="Create vault key">
      <h2>{registered ? "Your key is not in this browser" : "Set up your vault"}</h2>
      {registered ? (
        <div className="alert alert-warning stack">
          <strong>You already have a vault key</strong>
          <span className="small">It was made on another device, or this browser&apos;s data was cleared. If you can, bring it back:
            use your key backup file below, or <Link href="/settings/account#vault-recovery">your recovery key or trusted contacts</Link>.</span>
          <span className="small">A new key replaces it. What you saved with the old key cannot be opened with the new one, your connections
            are told that your key changed, and you may be asked to sign in again. The old key&apos;s fingerprint
            starts <code>{formatFingerprint(fingerprint(registered.public_key), 4)}</code>.</span>
          <label className="check small">
            <input type="checkbox" checked={ack} onChange={(e) => onAck(e.target.checked)} /> <span>Replace my vault key</span>
          </label>
        </div>
      ) : (
        <p className="muted">Your browser makes a key that locks everything you put in the vault. The key never goes to Agora. Choose a passphrase to
          protect it here: you type it each time you open the vault.</p>
      )}
      <div className="field">
        <label htmlFor="vault-pass1">Passphrase ({MIN_PASSPHRASE}+ characters)</label>
        <input id="vault-pass1" name="pass1" type="password" minLength={MIN_PASSPHRASE} required autoComplete="new-password" aria-describedby="vault-pass1-h" />
        <span id="vault-pass1-h" className="hint">A few unrelated words are easy to remember and hard to guess. Agora cannot reset it.</span>
      </div>
      <div className="field">
        <label htmlFor="vault-pass2">Repeat passphrase</label>
        <input id="vault-pass2" name="pass2" type="password" minLength={MIN_PASSPHRASE} required autoComplete="new-password" />
      </div>
      <div><button className="btn btn-primary" disabled={busy || (!!registered && !ack)}>{busy ? "Making your key…" : registered ? "Make a new key" : "Set up my vault"}</button></div>
    </form>
  );
}

export function RestoreForm({ onSubmit, busy }: { onSubmit: Submit; busy: boolean }) {
  return (
    <details>
      <summary>I have a key backup file</summary>
      <form onSubmit={onSubmit} className="stack" aria-label="Restore vault key" style={{ marginTop: 8 }}>
        <div className="field">
          <label htmlFor="vault-file">Key backup file</label>
          <input id="vault-file" name="file" type="file" accept="application/json,.json" />
        </div>
        <div className="field">
          <label htmlFor="vault-restore-pass">The passphrase it was saved with</label>
          <input id="vault-restore-pass" name="pass" type="password" required autoComplete="current-password" />
        </div>
        <div><button className="btn" disabled={busy}>{busy ? "Restoring…" : "Use this key"}</button></div>
      </form>
    </details>
  );
}
