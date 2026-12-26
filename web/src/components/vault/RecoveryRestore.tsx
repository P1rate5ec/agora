"use client";
import { formatAbsolute, formatDay } from "@/lib/format";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ConfirmButton } from "@/components/Confirm";
import { vaultBackup, type RecoveryRequest } from "@/lib/api/vaultbackup";
import {
  clearTempIdentity, combineShares, decryptBackup, keyCheck, loadTempIdentity, nextTempIdentity, parseRecoveryKey, safetyCode,
} from "@/lib/crypto/recovery";
import type { Identity } from "@/lib/vault/crypto";
import { myRegisteredKey } from "@/lib/vault/keyChange";
import { ErrorState, Skeleton } from "@/components/kit";
import { Feedback, isNotFound, NewPassphraseFields, outcomeUnknown, readNewPassphrase, storeEarlierIdentity, storeRecoveredIdentity, useAction } from "./recoveryShared";

const SENT = "Request sent. Tell your contacts the safety code below when they call.";
const STATE = { pending: "has not answered yet", approved: "approved", declined: "declined" };

async function fetchBackup() {
  try {
    return await vaultBackup.getBackup();
  } catch (e) {
    if (isNotFound(e)) throw new Error("There is no recovery backup for your account.");
    throw e;
  }
}

/** `userId` files keys on this device; `memberId` is what backups and shares are bound to (older ones used `userId`). */
interface Props { userId: string; memberId: string; iterations?: number }

/** Lost device: restore the vault key with the recovery key, or with help from trusted contacts. */
export function RecoveryRestore({ userId, memberId, iterations }: Props) {
  const { busy, err, note, run } = useAction();

  function withKey(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    void run(async () => {
      const pass = readNewPassphrase(fd);
      const key = await parseRecoveryKey(String(fd.get("rkey") ?? ""));
      const [backup, check] = [await fetchBackup(), await keyCheck(key)];
      const earlier = backup.key_check === check ? undefined : backup.previous.find((b) => b.key_check === check);
      const bundle = await decryptBackup(key, [memberId, userId], earlier ?? backup);
      const isCurrent = !earlier || (await myRegisteredKey()).key?.public_key === bundle.vault.public_key;
      return (isCurrent ? storeRecoveredIdentity : storeEarlierIdentity)(userId, bundle, pass, iterations);
    });
  }

  return (
    <div className="stack">
      <Feedback err={err} note={note} />
      <details>
        <summary>Restore with my recovery key</summary>
        <form onSubmit={withKey} className="stack" aria-label="Restore with recovery key" style={{ marginTop: 8 }}>
          <div className="field">
            <label htmlFor="vr-restore-key">Recovery key</label>
            <input id="vr-restore-key" name="rkey" required autoComplete="off" spellCheck={false} />
          </div>
          <NewPassphraseFields idPrefix="vr-restore" />
          <button className="btn" disabled={busy}>{busy ? "Restoring…" : "Restore my vault key"}</button>
        </form>
      </details>
      <details>
        <summary>Restore with help from my trusted contacts</summary>
        <SocialRecovery userId={userId} memberId={memberId} iterations={iterations} />
      </details>
    </div>
  );
}

function SocialRecovery({ userId, memberId, iterations }: Props) {
  const { busy, err, note, run } = useAction();
  const [req, setReq] = useState<RecoveryRequest | null>(null);
  const [temp, setTemp] = useState<Identity | null>(null);
  const [code, setCode] = useState<string | null>(null);
  // Until it is known whether a request is open, a new one cannot be started.
  const [state, setState] = useState<"loading" | "failed" | "known">("loading");

  const refresh = useCallback(async () => {
    const r = await vaultBackup.myRequest();
    const t = r && (await loadTempIdentity(userId, r.temp_public_key));
    setReq(r);
    setTemp(t);
    setCode(t ? await safetyCode(t.publicKeyB64) : null);
    setState("known");
    return r;
  }, [userId]);

  // eslint-disable-next-line react-hooks/set-state-in-effect -- state is set after the awaited fetch, not synchronously
  useEffect(() => { void refresh().catch(() => setState("failed")); }, [refresh]);

  const open = req?.status === "open";

  async function ask(): Promise<string> {
    const t = await nextTempIdentity(userId).catch(() => {
      throw new Error("This browser could not keep the key for the request, so nothing was sent. Allow this site to store data and try again.");
    });
    try {
      await vaultBackup.createRequest(t.publicKeyB64);
    } catch (e) {
      // Refused, or only the answer got lost: what is open now decides.
      const now = await refresh().catch(() => { setState("failed"); return null; });
      if (!outcomeUnknown(e) || now?.status !== "open" || now.temp_public_key !== t.publicKeyB64) throw e;
      return SENT;
    }
    await refresh().catch(() => setState("failed"));
    return SENT;
  }

  function finish(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    void run(async () => {
      const pass = readNewPassphrase(fd);
      if (!req || !temp) throw new Error("This recovery request was not started on this device");
      const backup = await fetchBackup();
      const key = await combineShares(req.shares, temp, [memberId, userId], backup.key_check);
      const bundle = await decryptBackup(key, [memberId, userId], backup);
      const msg = await storeRecoveredIdentity(userId, bundle, pass, iterations);
      // The key is back, whatever happens to the request now.
      const closed = await vaultBackup.complete(req.id).then(() => true, () => false);
      if (closed) await clearTempIdentity(userId);
      await refresh().catch(() => undefined);
      return `${msg}${closed ? "" : " The request could not be closed: cancel it below."} Set up a new recovery key below, because your contacts have now seen this request.`;
    });
  }

  if (state === "loading") return <Skeleton variant="line" count={2} label="Looking for an open request" />;
  if (state === "failed") {
    return <ErrorState compact message="Could not check whether you already have an open request." onRetry={() => { setState("loading"); void refresh().catch(() => setState("failed")); }} />;
  }
  return (
    <div className="stack" style={{ marginTop: 8 }}>
      <Feedback err={err} note={note} />
      {!open && (
        <>
          <p className="small muted">Your trusted contacts get a notice. Each must confirm it is really you by a call or in person
            before approving. For your safety, nothing is released until 24 hours after you ask, and you get an alert
            so you can cancel if it was not you.</p>
          <div>
            <ConfirmButton label="Ask my trusted contacts" question="Start a recovery request from this device?" yesLabel="Start" danger={false}
              onConfirm={() => run(ask)} />
          </div>
        </>
      )}
      {open && req && (
        <div className="stack" aria-label="Your recovery request">
          {!temp && (
            <p role="alert" className="alert alert-warning">A vault recovery request for your account is open but was not started on this
              device. If it was not you, cancel it now and change your sign-in details.</p>
          )}
          {code && <p>Safety code for your contacts: <strong data-testid="safety-code" style={{ fontSize: "1.2em" }}>{code}</strong>
            <br /><span className="small muted">Call each contact, or meet them, and read it out. They need all 25 digits. Do not send it by message.</span></p>}
          <p className="small">{req.approvals} of {req.threshold} approvals.{" "}
            {req.released ? "The waiting period is over." : `You can finish after ${formatAbsolute(req.release_at)}.`}{" "}
            The request ends {formatDay(req.expires_at)}.</p>
          <ul className="small">
            {req.contacts.map((c) => <li key={c.contact_id}>{c.display_name || "A former member"}: {STATE[c.state]}</li>)}
          </ul>
          {req.released && temp && req.approvals >= req.threshold && (
            <form onSubmit={finish} className="stack" aria-label="Finish recovery">
              <NewPassphraseFields idPrefix="vr-social" />
              <button className="btn btn-primary" disabled={busy}>{busy ? "Recovering…" : "Finish recovery"}</button>
            </form>
          )}
          <div className="row">
            <button type="button" className="btn btn-sm" onClick={() => void run(async () => { await refresh(); })}>Refresh</button>
            <ConfirmButton label="Cancel request" question="Cancel this recovery request?" yesLabel="Cancel request"
              onConfirm={() => run(async () => {
                await vaultBackup.cancel(req.id);
                if (temp) await clearTempIdentity(userId);
                await refresh();
                return "Recovery request cancelled.";
              })} />
          </div>
        </div>
      )}
    </div>
  );
}
