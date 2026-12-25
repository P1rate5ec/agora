"use client";
import { useEffect, useState } from "react";
import { VaultKeyPanel } from "@/components/vault/VaultKeyPanel";
import { useAuth } from "@/lib/auth/AuthProvider";
import { safetyCode } from "@/lib/crypto/recovery";
import { loadWrappedIdentity, type Identity } from "@/lib/vault/crypto";
import { myRegisteredKey } from "@/lib/vault/keyChange";

/** The code this person reads out on a call. Worked out from the key in this browser, never from what the server
 * says the key is: that is what makes a swapped key show. */
export function MyKey({ why, identity, onIdentity }: { why: string; identity: Identity | null; onIdentity: (id: Identity | null) => void }) {
  const { session } = useAuth();
  const userId = session?.userId ?? "anon";
  const [seen, setSeen] = useState<{ code: string | null; registered: boolean; same: boolean; unknown: boolean } | null>(null);
  const [open, setOpen] = useState(false);
  const [again, setAgain] = useState(0);
  const unlocked = identity?.publicKeyB64;
  useEffect(() => {
    let live = true;
    void (async () => {
      const here = unlocked ?? (await loadWrappedIdentity(userId).catch(() => null))?.public_key ?? null;
      const reg = await myRegisteredKey().then((r) => r.key?.public_key ?? null, () => undefined);
      const code = here ? await safetyCode(here) : null;
      if (live) setSeen({ code, registered: !!reg, same: !here || reg === here, unknown: reg === undefined });
    })();
    return () => { live = false; };
  }, [userId, unlocked, again]);
  if (!seen) return null;
  if (seen.unknown) return (  // never "you have no key": that would invite a member to replace the one they have
    <div role="alert" className="alert alert-warning">Could not check your vault key just now. <button type="button" className="btn btn-sm" onClick={() => setAgain(again + 1)}>Try again</button></div>
  );
  const ok = !!seen.code && seen.registered && seen.same;
  return (
    <div className="stack" role="group" aria-label="Your vault key">
      {ok ? (
        <p style={{ margin: 0 }}>Your code: <strong><code>{seen.code}</code></strong><br /><span className="small muted">{why}</span></p>
      ) : (
        <p role="note" className="alert alert-warning">{!seen.registered ? "You have no vault key yet. You need one for this deposit."
          : !seen.code ? "Your vault key is not in this browser. Restore it here from your backup, or use the device where you made it."
            : "The vault key in this browser is not the one registered for your account. Open the key panel and sort this out before you read out a code."}</p>
      )}
      {/* stays open after making a key, so that its backup can be downloaded */}
      {open && identity && ok && <VaultKeyPanel identity={identity} onIdentity={onIdentity} />}
      {!ok && (open || identity ? <VaultKeyPanel identity={identity} onIdentity={onIdentity} />
        : <div><button type="button" className="btn" onClick={() => setOpen(true)}>{seen.registered ? "Open the key panel" : "Set up my vault key"}</button></div>)}
    </div>
  );
}
