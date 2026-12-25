"use client";
import { type FormEvent } from "react";
import { rewrapIdentity, saveWrappedIdentity, type WrappedIdentity } from "@/lib/vault/crypto";
import { Feedback, NewPassphraseFields, readNewPassphrase, useAction } from "./recoveryShared";

/** Another passphrase for the key in this browser. The key itself, and everything locked with it, stays the same. */
export function ChangePassphrase({ userId, stored, onStored }: { userId: string; stored: WrappedIdentity; onStored: (w: WrappedIdentity) => void }) {
  const { busy, err, note, run } = useAction();
  function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const fd = new FormData(form);
    void run(async () => {
      const w = await rewrapIdentity(stored, String(fd.get("oldpass") ?? ""), readNewPassphrase(fd));
      await saveWrappedIdentity(userId, w);
      form.reset();
      onStored(w);
      return "Passphrase changed in this browser. A key backup file you saved before still opens with the old one: download a new file and delete the old.";
    });
  }
  return (
    <form onSubmit={save} className="stack" aria-label="Change passphrase">
      <Feedback err={err} note={note} />
      <div className="field">
        <label htmlFor="cp-old">Your passphrase now</label>
        <input id="cp-old" name="oldpass" type="password" required autoComplete="current-password" />
      </div>
      <NewPassphraseFields idPrefix="cp" />
      <div><button className="btn btn-sm" disabled={busy}>{busy ? "Changing…" : "Change passphrase"}</button></div>
    </form>
  );
}
