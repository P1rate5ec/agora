"use client";
import { useEffect, useState } from "react";
import { Glyph } from "@/components/Glyph";
import { account } from "@/lib/api/account";
import { useApi } from "@/lib/useApi";
import { useAuth } from "@/lib/auth/AuthProvider";
import { vaultBackup, type StoredBackup } from "@/lib/api/vaultbackup";
import { loadTempIdentity } from "@/lib/crypto/recovery";
import { IncomingRecovery } from "./IncomingRecovery";
import { RecoveryKeySetup } from "./RecoveryKeySetup";
import { RecoveryRestore } from "./RecoveryRestore";
import { TrustedContacts } from "./TrustedContacts";
import { ErrorState, Skeleton } from "@/components/kit";
import { isNotFound } from "./recoveryShared";

/**
 * Settings > Vault recovery (card id "vault-recovery"). Recovery key backup, trusted contacts, restore on a new
 * device, and requests from people who chose you. All key material stays on the device; Agora stores ciphertext only.
 * `iterations` lowers the passphrase KDF cost in tests only.
 */
export function VaultRecoverySection({ iterations }: { iterations?: number } = {}) {
  const { session } = useAuth();
  // Two ids: keys on this device are filed under the sign-in id; backups and shares are bound to the Agora member id,
  // the one the server and the trusted contacts know.
  const userId = session?.userId ?? "anon";
  const me = useApi(() => account.me(), [userId]);
  const memberId = me.data?.user_id;
  const [loadErr, setLoadErr] = useState(false);
  const [backup, setBackup] = useState<StoredBackup | null | undefined>(undefined);
  const [freshKey, setFreshKey] = useState<Uint8Array | null>(null);
  const [foreignRequest, setForeignRequest] = useState(false);

  useEffect(() => {
    let live = true;
    vaultBackup.getBackup()
      .then((b) => { if (live) setBackup(b); })
      .catch((e: unknown) => { if (live) { if (isNotFound(e)) setBackup(null); else setLoadErr(true); } });
    vaultBackup.myRequest()
      .then(async (r) => r?.status === "open" && !(await loadTempIdentity(userId, r.temp_public_key)))
      .then((foreign) => { if (live) setForeignRequest(foreign); })
      .catch(() => undefined);
    return () => { live = false; };
  }, [userId]);

  return (
    <section id="vault-recovery" className="card stack" aria-labelledby="vault-recovery-h">
      <h2 id="vault-recovery-h" className="gh"><Glyph k="key" />Vault recovery</h2>
      <p className="small muted">Your vault is encrypted on your device (not independently reviewed yet), so what Agora stores cannot be opened without your key, and nobody can reset your passphrase. Set up a way
        back in before you need it.</p>
      <IncomingRecovery userId={userId} />
      {foreignRequest && (
        <p role="alert" className="alert alert-error">A vault recovery request for your account is open. If you did not start it,
          cancel it under &quot;Lost your device?&quot; below and change your sign-in details.</p>
      )}
      {loadErr || me.error ? <ErrorState message="Your recovery settings could not be loaded." onRetry={() => window.location.reload()} compact />
        : backup === undefined || !memberId ? <Skeleton variant="line" count={2} label="Loading key backup" /> : (
        <>
          <h3>Recovery key</h3>
          <RecoveryKeySetup userId={userId} memberId={memberId} backup={backup}
            onChange={(b, key) => { setBackup(b); setFreshKey(key ?? null); }} />
          <h3>Trusted contacts (optional)</h3>
          <TrustedContacts backup={backup} recoveryKey={freshKey} userId={userId} memberId={memberId} />
          <h3>Lost your device?</h3>
          <RecoveryRestore userId={userId} memberId={memberId} iterations={iterations} />
        </>
      )}
    </section>
  );
}
