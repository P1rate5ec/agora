"use client";
import { formatAbsolute } from "@/lib/format";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { ConfirmButton } from "@/components/Confirm";
import { vaultBackup, type HeldShare, type IncomingRequest } from "@/lib/api/vaultbackup";
import { rewrapShare, safetyCode } from "@/lib/crypto/recovery";
import { importIdentity, loadWrappedIdentity, type Envelope } from "@/lib/vault/crypto";
import { Feedback, useAction } from "./recoveryShared";
import "@/styles/vault.css";

/** For trusted contacts: whose shares I hold, and recovery requests waiting for my answer. */
export function IncomingRecovery({ userId }: { userId: string }) {
  const { err, note, run } = useAction();
  const [items, setItems] = useState<IncomingRequest[]>([]);
  const [held, setHeld] = useState<HeldShare[]>([]);

  const load = useCallback(async () => {
    const [i, h] = await Promise.all([vaultBackup.incoming(), vaultBackup.held()]);
    setItems(i);
    setHeld(h);
  }, []);
  // eslint-disable-next-line react-hooks/set-state-in-effect -- state is set after the awaited fetch, not synchronously
  useEffect(() => { void load().catch(() => undefined); }, [load]);

  if (!items.length && !held.length) return null;
  return (
    <div className="stack" aria-label="Helping others recover">
      <h3>Helping others recover</h3>
      <Feedback err={err} note={note} />
      {held.length > 0 && (
        <>
          <p className="small muted">These people chose you as a trusted contact. You hold one locked piece of their recovery key: you cannot read it, and it is
            useless on its own. If they lose their device, they will call you.</p>
          <ul className="vault-rows small">
            {held.map((h) => (
              <li key={h.owner_id} className="spread">
                <Link href={`/profile/${encodeURIComponent(h.owner_id)}`}>{h.display_name || "A connection"}</Link>
                <ConfirmButton label="Stop helping" yesLabel="Stop helping" question={`Stop being a trusted contact for ${h.display_name || "this connection"}? They are told, so they can choose someone else.`}
                  onConfirm={() => run(async () => { await vaultBackup.stopHolding(h.owner_id); await load(); return "Done. They were told."; })} />
              </li>
            ))}
          </ul>
        </>
      )}
      {items.map((r) => (
        <IncomingItem key={r.id} r={r} userId={userId}
          onDone={(msg) => run(async () => { await load(); return msg; })} />
      ))}
    </div>
  );
}

function IncomingItem({ r, userId, onDone }: { r: IncomingRequest; userId: string; onDone: (msg: string) => Promise<void> }) {
  const { busy, err, run } = useAction();
  const [confirmed, setConfirmed] = useState(false);
  const name = r.display_name || "A connection";
  /** Locked once: the same piece sent again after a lost answer is not a second answer. */
  const piece = useRef<Envelope | null>(null);

  function approve(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    void run(async () => {
      const typed = String(fd.get("code") ?? "").replace(/\D/g, "");
      if (typed !== (await safetyCode(r.temp_public_key)).replace(/\D/g, "")) {
        throw new Error("The safety code does not match. Do not approve: someone else may be trying to get in.");
      }
      const w = await loadWrappedIdentity(userId);
      if (!w) throw new Error("Your vault key is not on this device. Open this on the device that has your vault.");
      const me = await importIdentity(w, String(fd.get("pass") ?? ""));
      piece.current ??= await rewrapShare(r.my_envelope, me, r.temp_public_key, r.owner_id);
      await vaultBackup.approve(r.id, piece.current);
      await onDone(`Thanks. Your piece was sent to ${name}'s new device.`);
    });
  }

  return (
    <article className="card stack" aria-label={`Recovery request from ${name}`}>
      <p><strong>{name}</strong> asks for help getting back into their vault (asked {formatAbsolute(r.created_at)}).</p>
      <p role="note" className="alert alert-warning">Only approve after you have called {name} or met them in person and they told you
        the safety code themselves. Never approve because of a message, email or post alone: if their account was taken over,
        that could be the attacker.</p>
      {err && <Feedback err={err} note={null} />}
      <label className="check">
        <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
        I spoke to {name} by phone, video or in person
      </label>
      {confirmed && (
        <form onSubmit={approve} className="stack" aria-label={`Approve recovery for ${name}`}>
          <div className="field">
            <label htmlFor={`vr-code-${r.id}`}>Safety code {name} read to you</label>
            <input id={`vr-code-${r.id}`} name="code" required inputMode="numeric" autoComplete="off" />
          </div>
          <div className="field">
            <label htmlFor={`vr-mypass-${r.id}`}>Your vault passphrase</label>
            <input id={`vr-mypass-${r.id}`} name="pass" type="password" required autoComplete="current-password" />
          </div>
          <button className="btn btn-primary" disabled={busy}>{busy ? "Approving…" : "Approve"}</button>
        </form>
      )}
      <div>
        <ConfirmButton label="Decline" question={`Decline ${name}'s request?`} yesLabel="Decline"
          onConfirm={() => run(async () => { await vaultBackup.decline(r.id); await onDone("Declined."); })} />
      </div>
    </article>
  );
}
