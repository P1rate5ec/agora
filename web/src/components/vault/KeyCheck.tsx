"use client";
import { formatDay } from "@/lib/format";
import { useEffect, useState } from "react";
import { vault } from "@/lib/api";
import { ApiError } from "@/lib/api/http";
import type { KeyFingerprint } from "@/lib/api/vault";
import { fingerprint, safetyNumber } from "@/lib/vault/fingerprint";

/** What the share form needs to know about the recipient's key. `fingerprint` is computed in this browser. */
export interface KeyState {
  publicKey: string;
  fingerprint: string;
  /** Needs an explicit confirmation before sharing: the key changed recently or since I verified it. */
  needsAck: boolean;
  /** The server's reported fingerprint does not match the key it handed out: never share. */
  inconsistent: boolean;
}

/**
 * Safety number and verification for one contact's vault key. The number is computed here from my key and the
 * key the server returned; the contact sees the same number on their device. Compare it by call or in person.
 */
export function KeyCheck({ userId, name, myPublicKey, onState, purpose = "share" }: {
  userId: string; name: string; myPublicKey: string; onState: (s: KeyState | null) => void;
  /** "recovery": choosing a trusted contact, who gets a piece of the recovery key instead of an entry. */
  purpose?: "share" | "recovery";
}) {
  const go = purpose === "share" ? "share" : "choose them";
  const [tick, setTick] = useState(0);
  const key = `${userId}:${tick}`;
  const [res, setRes] = useState<{ key: string; info?: KeyFingerprint; err?: string } | null>(null);
  const [open, setOpen] = useState(false);
  const [saveErr, setSaveErr] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    vault.fingerprint(userId)
      .then((f) => {
        if (!live) return;
        setRes({ key, info: f });
        const local = fingerprint(f.public_key);
        const changed = f.status === "changed" || (!!f.verified_fingerprint && f.verified_fingerprint !== local);
        onState({ publicKey: f.public_key, fingerprint: local, needsAck: changed || !!f.recently_changed,
          inconsistent: !!f.fingerprint && f.fingerprint !== local });
      })
      .catch((e: unknown) => {
        if (!live) return;
        setRes({ key, err: e instanceof ApiError && e.status === 404 ? `${name} has not set up their vault yet. Ask them to open the Idea Vault once, then ${purpose === "share" ? "share again" : "come back, or choose someone else"}.`
          : `${name}'s key could not be loaded. Try again in a moment.` });
        onState(null);
      });
    return () => { live = false; };
    // onState is a state setter from the parent; name only changes with userId
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const cur = res?.key === key ? res : null;
  const info = cur?.info ?? null;
  if (cur?.err) return <p role="status" className="small">{cur.err}</p>;
  if (!info) return <p className="small muted">Checking {name}&apos;s key…</p>;
  const local = fingerprint(info.public_key);
  const changed = info.status === "changed" || (!!info.verified_fingerprint && info.verified_fingerprint !== local);
  const verified = !changed && info.verified_fingerprint === local;
  async function markVerified() {
    setSaveErr(null);
    try {
      await vault.verifyKey(userId, local);
      setTick((t) => t + 1);
    } catch (e) {
      setSaveErr(e instanceof Error ? e.message : "Could not save");
    }
  }
  return (
    <div className="stack" style={{ gap: 6 }} role="group" aria-label={`${name}'s vault key`}>
      {info.fingerprint && info.fingerprint !== local && (
        <p role="alert" className="alert alert-error">The key Agora sent for {name} does not match its reported fingerprint. Do not {go}; tell support.</p>
      )}
      {changed && (
        <p role="alert" className="alert alert-error">
          <strong>{name}&apos;s vault key changed since you checked it.</strong> Before you {go}, call them or meet and compare the safety number below.
          If they did not change their key, do not {go}.
        </p>
      )}
      {!changed && info.recently_changed && (
        <p role="alert" className="alert alert-warning">{name} changed their vault key {info.changed_at ? `on ${formatDay(info.changed_at)}` : "recently"}. Compare the safety number with them first.</p>
      )}
      {verified ? <p className="small">You checked {name}&apos;s key{info.verified_at ? ` on ${formatDay(info.verified_at)}` : ""}, and it has not changed.</p>
        : !changed && !info.recently_changed && (
          <p className="small muted">You have not checked {name}&apos;s key. {purpose === "share" ? "For anything sensitive, compare" : "Compare"} the safety number first: it shows that nobody, not even Agora, put another key in between.</p>
        )}
      <details open={open || changed || !!info.recently_changed} onToggle={(e) => setOpen(e.currentTarget.open)}>
        <summary className="small">Safety number with {name}</summary>
        <div className="stack small" style={{ marginTop: 8 }}>
          <p><code aria-label="Safety number" style={{ fontSize: "1.1em", overflowWrap: "anywhere" }}>{safetyNumber(myPublicKey, info.public_key)}</code></p>
          <p className="muted">Call {name} or meet them, and read it to each other. {name} sees the same number when choosing you under Share. If the numbers differ, do not {go}. Do not
            send the number by message.</p>
          {!verified && <div><button type="button" className="btn btn-sm" onClick={() => void markVerified()}>We compared it and it matches</button></div>}
        </div>
      </details>
      {saveErr && <p role="alert" className="small">{saveErr}</p>}
    </div>
  );
}
