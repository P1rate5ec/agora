"use client";
import { useState, type FormEvent } from "react";
import { useAuth } from "@/lib/auth/AuthProvider";
import { useApi } from "@/lib/useApi";
import { chosenFile } from "./download";
import { importIdentity, loadOldIdentities, parseWrappedIdentity, type Identity } from "@/lib/vault/crypto";

/** Entries locked with a key the member had before. With that key (kept in this browser, or in a backup file) they are
 * locked again with the current one: the entry key moves, the content and its time stamp stay as they are. */
export function EarlierKey({ count, onKey }: { count: number; onKey: (old: Identity) => Promise<number> }) {
  const { session } = useAuth();
  const old = useApi(() => loadOldIdentities(session?.userId ?? "anon"), [session?.userId]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const kept = old.data ?? [];
  const what = count === 1 ? "One entry is" : `${count} entries are`;

  async function open(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    const file = chosenFile(e.currentTarget, "file");
    const pass = String(fd.get("pass") ?? "");
    setBusy(true);
    setErr(null);
    try {
      const candidates = file ? [parseWrappedIdentity(await file.text())] : kept;
      if (!candidates.length) throw new Error("Choose the backup file of your earlier key");
      let opened = 0;
      let unlocked = false;
      for (const w of candidates) {
        const id = await importIdentity(w, pass).catch(() => null);
        if (!id) continue;
        unlocked = true;
        opened += await onKey(id);
      }
      if (!unlocked) throw new Error("Wrong passphrase. Use the one you had with the earlier key.");
      if (!opened) throw new Error("That key does not open these entries. Try another backup file.");
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Could not open them");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="alert alert-warning stack" onSubmit={open} aria-label="Open entries locked with an earlier key">
      <span><strong>{what} locked with an earlier vault key.</strong> {kept.length ? "That key is still in this browser. Type the passphrase you used with it."
        : "Choose the backup file of that key and type its passphrase."} Then your current key opens {count === 1 ? "it" : "them"} too.</span>
      <div className="field">
        <label htmlFor="ek-file">{kept.length ? "Backup file (only if the passphrase alone does not work)" : "Key backup file"}</label>
        <input id="ek-file" name="file" type="file" accept="application/json,.json" />
      </div>
      <div className="field"><label htmlFor="ek-pass">Earlier passphrase</label><input id="ek-pass" name="pass" type="password" required autoComplete="off" /></div>
      {err && <p role="alert">{err}</p>}
      <div><button className="btn btn-sm" disabled={busy}>{busy ? "Working…" : "Unlock with the earlier key"}</button></div>
    </form>
  );
}
