"use client";
import { useState } from "react";
import Link from "next/link";
import { ApiError } from "@/lib/api/http";
import { vaultBackup } from "@/lib/api/vaultbackup";
import { useApi } from "@/lib/useApi";

/** Says so when losing this browser would mean losing the vault: no recovery key, or one made for an earlier key. */
export function BackupNudge({ keyChangedAt }: { keyChangedAt: string | null }) {
  const [hidden, setHidden] = useState(false);
  const backup = useApi(async () => {
    try {
      return { at: (await vaultBackup.getBackup()).updated_at };
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) return { at: null };
      throw e;
    }
  }, []);
  if (hidden || !backup.data) return null;
  const { at } = backup.data;
  const outdated = !!at && !!keyChangedAt && Date.parse(at) < Date.parse(keyChangedAt);
  if (at && !outdated) return null;
  return (
    <div role="note" className="alert alert-warning stack">
      <span>{outdated ? <><strong>Your recovery key is out of date.</strong> It was made for your earlier vault key and cannot bring this one back.</>
        : <><strong>There is no way back in yet.</strong> If you lose this device or forget your passphrase, your vault is gone: Agora cannot open it for you.</>}</span>
      <div className="row">
        <Link className="btn btn-sm btn-primary" href="/settings/account#vault-recovery">{outdated ? "Make a new recovery key" : "Set up a recovery key"}</Link>
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => setHidden(true)}>Later</button>
      </div>
    </div>
  );
}
