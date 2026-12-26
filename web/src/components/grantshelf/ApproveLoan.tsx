"use client";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { grantshelf, type BorrowerKey, type LentLoan } from "@/lib/api/grantshelf";
import { formatDay } from "@/lib/format";
import { unwrapKey, wrapKey, type Envelope, type Identity } from "@/lib/vault/crypto";
import { fingerprint, formatFingerprint } from "@/lib/vault/fingerprint";
import { Select, Skeleton } from "@/components/kit";
import { message, PART_LABELS } from "./shared";

const TIMES = [{ value: "24", label: "24 hours" }, { value: "72", label: "3 days" }, { value: "168", label: "7 days" }, { value: "336", label: "14 days" }, { value: "720", label: "30 days (longest)" }];

/** Lock the text's key to the borrower's key, here in the lender's browser, and lend it for a limited time. */
export function ApproveLoan({ loan, identity, onDone, onCancel }: { loan: LentLoan; identity: Identity; onDone: () => void; onCancel: () => void }) {
  const [k, setK] = useState<BorrowerKey | null>(null);
  const [ack, setAck] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  /** Locked once: the same approval sent again after a lost answer counts as one. */
  const sent = useRef<{ what: string; key: Envelope } | null>(null);
  useEffect(() => {
    let live = true;
    grantshelf.borrowerKey(loan.id).then((x) => { if (live) setK(x); }).catch((x: unknown) => { if (live) setErr(message(x)); });
    return () => { live = false; };
  }, [loan.id]);
  // computed here from the key that is really used, never taken from the server
  const local = k ? fingerprint(k.public_key) : null;
  const wrong = !!k && k.fingerprint !== local;

  async function approve(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const hours = Number(new FormData(e.currentTarget).get("hours"));
    if (!k || !local || wrong || !loan.application) return;
    setBusy(true);
    setErr(null);
    try {
      const doc = await grantshelf.doc(loan.application.id, loan.part, false);
      const key = await unwrapKey(doc.owner_wrapped_key, identity).catch(() => { throw new Error("This text was locked with an earlier vault key. Put it on the shelf again, then approve."); });
      const what = `${doc.sha256}|${k.public_key}`;
      if (sent.current?.what !== what) sent.current = { what, key: await wrapKey(key, k.public_key) };
      await grantshelf.approve(loan.id, { wrapped_key: sent.current.key, expires_in_hours: hours, recipient_fingerprint: local,
        acknowledge_key_change: k.recently_changed && ack, doc_sha256: doc.sha256 });
      onDone();
    } catch (x) {
      const now = await grantshelf.incoming().catch(() => []);
      if (now.find((l) => l.id === loan.id)?.state === "active") { onDone(); return; } // lent, only the answer got lost
      setErr(message(x));
      setBusy(false);
    }
  }
  return (
    <form className="vault-panel stack" onSubmit={approve} aria-label="Approve this loan">
      {!k && !err && <Skeleton variant="line" count={2} label="Loading the borrower's key" />}
      {k && local && (
        <>
          <p className="small">The {PART_LABELS[loan.part].toLowerCase()} is locked to this borrower&apos;s key, so only they can open it.</p>
          <p className="small">Key fingerprint: <code aria-label="Borrower's key fingerprint" style={{ overflowWrap: "anywhere" }}>{formatFingerprint(local)}</code></p>
          <p className="small muted">You do not know who the borrower is, so you cannot compare this with them. You rely on Agora to give you the right key. If that is not enough for this text, decline.</p>
          {wrong && <p role="alert" className="alert alert-error">This key does not match the fingerprint Agora reported. Do not approve; tell support.</p>}
          {k.recently_changed && (
            <label className="check small"><input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} />
              <span>The borrower&apos;s key changed{k.changed_at ? ` on ${formatDay(k.changed_at)}` : " recently"}. That happens with a new device, or when someone takes over an account. Lend it anyway.</span></label>
          )}
          <div className="field"><label htmlFor={`al-${loan.id}`}>For how long</label><Select id={`al-${loan.id}`} name="hours" defaultValue="72" options={TIMES} /></div>
        </>
      )}
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      <div className="row">
        {k && <button className="btn btn-sm btn-primary" disabled={busy || wrong || (k.recently_changed && !ack)}>{busy ? "Locking…" : "Lend it"}</button>}
        <button type="button" className="btn btn-sm btn-ghost" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
