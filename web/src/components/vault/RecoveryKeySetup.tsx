"use client";
import { formatDay } from "@/lib/format";
import { useState, type FormEvent } from "react";
import { ConfirmButton } from "@/components/Confirm";
import { vaultBackup, type NewBackup, type StoredBackup } from "@/lib/api/vaultbackup";
import { loadWrappedIdentity } from "@/lib/vault/crypto";
import {
  encryptBackup, formatRecoveryKey, generateRecoveryKey, keyGroups, revealIdentity,
} from "@/lib/crypto/recovery";
import { fingerprint } from "@/lib/vault/fingerprint";
import { isReauthRequired } from "@/lib/vault/keyChange";
import { Feedback, isNotFound, outcomeUnknown, SignInAgain, useAction } from "./recoveryShared";

/** `body` is encrypted once and sent again unchanged on a retry: Agora then knows it for the same one. */
type Pending = { key: Uint8Array; text: string; body: NewBackup; ask: number; replaces: StoredBackup | null };
const SAVED = "Recovery key saved. Keep it somewhere safe: Agora cannot show it again or reset it.";
const UNSURE = "Agora did not answer, so it is not certain whether this key was saved. Keep it: it may already be active. Press the button again to make sure.";

/** Asked again right before use: another device may have changed it since this page loaded. */
async function currentBackup(): Promise<StoredBackup | null> {
  try { return await vaultBackup.getBackup(); } catch (e) { if (isNotFound(e)) return null; throw e; }
}

/**
 * Make (or replace) the recovery key. The key is generated here, shown once, and the backup is uploaded only after the
 * member types one group back. The server gets ciphertext and a key check, never the key.
 */
export function RecoveryKeySetup({ userId, memberId, backup, onChange }: {
  userId: string;
  /** the Agora member id the backup is bound to */
  memberId: string;
  backup: StoredBackup | null;
  onChange: (b: StoredBackup | null, key?: Uint8Array) => void;
}) {
  const { busy, err, note, run } = useAction();
  const [reauth, setReauth] = useState(false);
  /** Like run, but a refusal because the sign-in is old becomes a button instead of an error. */
  const guarded = (fn: () => Promise<string | void>) => run(async () => {
    setReauth(false);
    try { return await fn(); } catch (e) { if (!isReauthRequired(e)) throw e; setReauth(true); }
  });
  const [pending, setPending] = useState<Pending | null>(null);
  const [copied, setCopied] = useState(false);
  /** Sent, and no answer came: the key shown may be the active one, so nobody is told to throw it away. */
  const [unsure, setUnsure] = useState(false);

  function start(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const pass = String(new FormData(e.currentTarget).get("pass") ?? "");
    void guarded(async () => {
      const w = await loadWrappedIdentity(userId);
      if (!w) throw new Error("There is no vault key on this device yet. Create one in the vault first.");
      const vault = await revealIdentity(w, pass);
      const replaces = await currentBackup();
      if (replaces?.key_check !== backup?.key_check) {
        onChange(replaces);
        throw new Error("Your recovery key was changed on another device a moment ago. Read what is said here now, then try again.");
      }
      if (replaces && !replaces.can_change) { setReauth(true); return; } // before a new key is shown and written down
      const key = generateRecoveryKey();
      const text = await formatRecoveryKey(key);
      const groups = keyGroups(text).length;
      const ask = globalThis.crypto.getRandomValues(new Uint32Array(1))[0]! % (groups - 1); // never the checksum group
      const body = { ...(await encryptBackup(key, memberId, { v: 1, created: new Date().toISOString(), vault })),
        key_fingerprint: fingerprint(vault.public_key), ...(replaces ? { expected_key_check: replaces.key_check } : {}) };
      setPending({ key, text, ask, replaces, body });
      setUnsure(false);
      setCopied(false);
    });
  }

  function confirm(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!pending) return;
    // the same forgiving reading as when the key is typed for a restore
    const typed = String(new FormData(e.currentTarget).get("group") ?? "").replace(/[\s-]/g, "").toUpperCase().replace(/[IL]/g, "1").replace(/O/g, "0");
    void guarded(async () => {
      if (typed !== keyGroups(pending.text)[pending.ask]) throw new Error("That group does not match. Check what you saved.");
      let saved: StoredBackup;
      try { saved = await vaultBackup.putBackup(pending.body); } catch (e) {
        if (!outcomeUnknown(e)) { if (isReauthRequired(e)) setUnsure(false); throw e; }
        setUnsure(true);
        const now = await currentBackup().catch(() => null);
        if (now?.key_check !== pending.body.key_check) throw new Error(UNSURE);
        saved = now;
      }
      onChange(saved, pending.key);
      setPending(null);
      return SAVED;
    });
  }

  function cancel() {
    if (!pending || !unsure) { setPending(null); return; }
    void guarded(async () => {
      const now = await currentBackup().catch(() => { throw new Error(UNSURE); });
      const active = now?.key_check === pending.body.key_check;
      onChange(now, active ? pending.key : undefined);
      setPending(null);
      return active ? `It was saved after all, and it is active. ${SAVED}` : "The new key was not saved.";
    });
  }

  async function copy() {
    if (!pending) return;
    try {
      await navigator.clipboard.writeText(pending.text);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  if (pending) {
    return (
      <div className="stack" aria-label="Your new recovery key">
        <Feedback err={err} note={note} />
        {reauth && <SignInAgain>Your sign-in is too old to save this. The key above is NOT active: sign in again and make a new one.</SignInAgain>}
        <p><strong>Write this down or save it in a password manager now.</strong> It is shown only once.
          Anyone with it and access to your account can open your vault.</p>
        {pending.replaces && <p>{pending.replaces.key_fingerprint === pending.body.key_fingerprint
          ? "Once you confirm, your old recovery key stops working. Keep the old one until then."
          : "Your earlier recovery key belongs to an earlier vault key. Keep it too: it is the only way back to entries still locked with that key."}</p>}
        <p className="recovery-key" data-testid="recovery-key"><code style={{ fontSize: "1.1em", wordBreak: "break-word" }}>{pending.text}</code></p>
        <div className="row">
          <button type="button" className="btn btn-sm" onClick={() => void copy()}>{copied ? "Copied" : "Copy"}</button>
          <button type="button" className="btn btn-sm btn-ghost" disabled={busy} onClick={cancel}>Cancel</button>
        </div>
        <form onSubmit={confirm} className="stack" aria-label="Confirm you saved the recovery key">
          <div className="field">
            <label htmlFor="vr-group">To confirm you saved it, type group {pending.ask + 1} (counting from the left)</label>
            <input id="vr-group" name="group" required maxLength={4} autoComplete="off" spellCheck={false} />
          </div>
          <button className="btn btn-primary" disabled={busy}>{busy ? "Saving…" : "I saved it, turn on recovery"}</button>
        </form>
      </div>
    );
  }

  return (
    <div className="stack">
      <Feedback err={err} note={note} />
      {reauth && <SignInAgain>For your safety, changing your recovery key needs a fresh sign-in. Sign in again, then come back here.</SignInAgain>}
      {backup ? (
        <p className="small">Recovery key backup is on (last changed {formatDay(backup.updated_at)}).
          If you replace the key, the old one no longer brings back your present vault, and you choose your trusted contacts again.
          A recovery key made for an earlier vault key keeps working for that one.</p>
      ) : (
        <p className="small">No recovery key yet. Without one, losing this device means losing your vault.</p>
      )}
      <form onSubmit={start} className="stack" aria-label={backup ? "Replace recovery key" : "Set up a recovery key"}>
        <div className="field">
          <label htmlFor="vr-pass">Your vault passphrase</label>
          <input id="vr-pass" name="pass" type="password" required autoComplete="current-password" />
          <span className="small muted">Needed to read your vault key on this device. It is not sent anywhere.</span>
        </div>
        <button className="btn" disabled={busy}>{busy ? "Working…" : backup ? "Replace recovery key" : "Set up a recovery key"}</button>
      </form>
      {!!backup?.previous.length && (
        <div className="stack small">
          <p>{backup.previous.length === 1 ? "One backup of an earlier vault key is" : `${backup.previous.length} backups of earlier vault keys are`} kept
            too ({backup.previous.map((b) => `made ${formatDay(b.created_at)}`).join(", ")}). Each opens only with the recovery key you were shown then. Entries still locked with an earlier key need it.</p>
          <div><ConfirmButton label="Delete earlier backups" yesLabel="Delete"
            question="Delete them? Entries still locked with an earlier vault key can then never be opened again, unless you have that key elsewhere."
            onConfirm={() => guarded(async () => { await vaultBackup.deleteEarlierBackups(); onChange({ ...backup, previous: [] }); return "Earlier backups deleted."; })} /></div>
        </div>
      )}
      {backup && (
        <div>
          <ConfirmButton label="Turn off recovery" question={backup.previous.length ? "Delete all backups, also those of earlier vault keys, and your trusted contacts' pieces?" : "Delete the backup and your trusted contacts' pieces?"} yesLabel="Delete"
            onConfirm={() => guarded(async () => { await vaultBackup.deleteBackup(); onChange(null); return "Recovery is off."; })} />
        </div>
      )}
    </div>
  );
}
