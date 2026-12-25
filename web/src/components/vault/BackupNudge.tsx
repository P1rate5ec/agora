"use client";
import { useState } from "react";
import Link from "next/link";
import { ApiError } from "@/lib/api/http";
import { vaultBackup } from "@/lib/api/vaultbackup";
import { useApi } from "@/lib/useApi";
import { fingerprint } from "@/lib/vault/fingerprint";

/** Says so when losing this browser would mean losing the vault: no recovery key, or one that holds another key than the
 * one in use. Compared by key, not by date: a key that was restored is newer than its backup, and the backup still fits. */
export function BackupNudge({ publicKey }: { publicKey: string }) {
  const [hidden, setHidden] = useState(false);
  const backup = useApi(async () => {
    try {
      return { has: true, holds: (await vaultBackup.getBackup()).key_fingerprint };
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) return { has: false, holds: null };
      throw e;
    }
  }, []);
  if (hidden || !backup.data) return null;
  const { has, holds } = backup.data;
  const outdated = has && !!holds && holds !== fingerprint(publicKey);
  if (has && !outdated) return null;
  return (
    <div role="note" className="alert alert-warning stack">
      <span>{outdated ? <><strong>Your recovery key is out of date.</strong> It was made for another vault key and cannot bring this one back.</>
        : <><strong>There is no way back in yet.</strong> If you lose this device or forget your passphrase, your vault is gone: Agora cannot open it for you.</>}</span>
      <div className="row">
        <Link className="btn btn-sm btn-primary" href="/settings/account#vault-recovery">{outdated ? "Make a new recovery key" : "Set up a recovery key"}</Link>
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => setHidden(true)}>Later</button>
      </div>
    </div>
  );
}
