"use client";
import { useState, type FormEvent } from "react";
import { vault, type VaultEntry } from "@/lib/api/vault";
import { formatAbsolute } from "@/lib/format";
import { decryptMeta, type Identity, unwrapKey } from "@/lib/vault/crypto";
import { checkProof, makeProof, readMeta, type ProofResult } from "@/lib/vault/entries";
import { chosenFile, downloadJson } from "./download";

export const isStamped = (e: VaultEntry) => !!e.timestamp?.at;
/** Outside time services besides Agora's own record: confirmed, on their way, or none used. */
function outside(e: VaultEntry): string {
  const others = Object.entries(e.timestamp?.methods ?? {}).filter(([m]) => m !== "local_chain").map(([, s]) => s);
  if (others.includes("complete")) return "A time service that Agora does not run has confirmed it too.";
  if (others.includes("pending")) return "An outside time service has been asked to confirm it; that can take a day.";
  return "No outside time service has confirmed it, so for now the time rests on Agora's own record.";
}

/** What the time stamp proves, in plain words, and the file needed to prove it later. */
export function EntryProof({ entry, identity }: { entry: VaultEntry; identity: Identity }) {
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function save() {
    setBusy(true);
    setErr(null);
    try {
      const seal = await vault.proof(entry.id);
      const k = await unwrapKey(entry.owner_wrapped_key!, identity);
      const { salt } = readMeta(entry.encrypted_meta ? await decryptMeta(entry.encrypted_meta, k) : {});
      downloadJson(`agora-proof-${entry.created_at.slice(0, 10)}.json`, makeProof(entry, salt, seal));
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Could not make the proof file");
    } finally {
      setBusy(false);
    }
  }
  if (!isStamped(entry)) return <p className="small">This entry is waiting for its time stamp. That normally takes a few minutes; the stamp will show the time it was made, not the time you saved the entry.</p>;
  return (
    <div className="stack small">
      <p>Stamped {formatAbsolute(entry.timestamp!.at)}. It shows that this exact content existed by then and has not changed since. {outside(entry)}</p>
      <p>It does not show who had the idea first, and it is not a patent.</p>
      {entry.commitment_legacy && <p>This is an older entry: anyone who can see its stamp could test a guess of short content against it.</p>}
      <p>To prove it later you need two things: the proof file, and the original content exactly as it is now (open the entry and choose
        &quot;Save a copy&quot;). Keep both outside Agora. If you delete the entry without them, nobody can prove anything with the stamp.</p>
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      <div><button type="button" className="btn btn-sm" disabled={busy} onClick={() => void save()}>{busy ? "Preparing…" : "Download proof file"}</button></div>
    </div>
  );
}

/** Anyone can check content against a proof file; nothing leaves the browser. */
export function ProofCheck() {
  const [res, setRes] = useState<ProofResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  async function check(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const [proof, content] = [chosenFile(e.currentTarget, "proof"), chosenFile(e.currentTarget, "content")];
    setRes(null);
    setErr(null);
    try {
      if (!proof || !content) throw new Error("Choose both files");
      setRes(await checkProof(await proof.text(), new Uint8Array(await content.arrayBuffer())));
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Could not check it");
    }
  }
  return (
    <details className="card">
      <summary>Check a proof file</summary>
      <form className="stack" aria-label="Check a proof file" onSubmit={check} style={{ marginTop: 12 }}>
        <p className="small muted">For a proof file you made, or one that someone gave you with the original content. Both files stay on your device.</p>
        <div className="field"><label htmlFor="pc-proof">Proof file</label><input id="pc-proof" name="proof" type="file" accept="application/json,.json" /></div>
        <div className="field"><label htmlFor="pc-content">Original content</label><input id="pc-content" name="content" type="file" /></div>
        {err && <p role="alert" className="alert alert-error">{err}</p>}
        {res && (
          <p role="status" className={`alert ${res.content && res.stamp ? "" : "alert-error"}`}>
            {!res.content ? "No match. This is not the content the proof was made for, or one of the files was changed."
              : !res.stamp ? "The content matches, but the time record in the file is damaged or missing, so it proves no time."
              : <>It matches. The file says this content existed by {formatAbsolute(res.at!)}. {res.outside
                ? "It also carries a confirmation from an outside time service, which an expert can check with standard tools."
                : "The time rests on Agora's own record; no outside time service has confirmed it."}</>}
          </p>
        )}
        <div><button className="btn btn-sm">Check</button></div>
      </form>
    </details>
  );
}
