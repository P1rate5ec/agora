"use client";
import { useState, type FormEvent } from "react";
import { vault, type StampRecord, type VaultEntry } from "@/lib/api/vault";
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

type Checked = ProofResult & { record: StampRecord | null };

/** What was really checked, and by whom. A file proves only that it belongs to the content: its date counts once Agora's
 * record says the same. */
function verdict({ content, stamp, ref, record }: Checked): { ok: boolean; text: string } {
  if (!content) return { ok: false, text: "No match. This is not the content the proof was made for, or one of the files was changed." };
  if (!stamp || !ref) return { ok: false, text: "The content matches, but the time record in the file is damaged or missing, so it proves no time." };
  if (!record) return { ok: false, text: "The content belongs to this file, but its date is unverified: Agora's record could not be asked just now. Anyone can write a file like this with any date, so try again before you rely on it." };
  if (!record.recorded) return { ok: false, text: "The content belongs to this file, but Agora's record does not have this time stamp. Do not rely on its date: the file was changed or made up." };
  return { ok: true, text: `It matches, and Agora's record confirms the time: this content existed by ${formatAbsolute(record.at ?? ref.at)}. ${record.outside === "complete"
    ? "The record also has a confirmation from a time service that Agora does not run." : "No outside time service has confirmed it yet, so the time rests on Agora's own record."}` };
}

/** Anyone can check content against a proof file. The files stay here; the stamp's number and fingerprint are looked up. */
export function ProofCheck() {
  const [res, setRes] = useState<Checked | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function check(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const [proof, content] = [chosenFile(e.currentTarget, "proof"), chosenFile(e.currentTarget, "content")];
    setRes(null);
    setErr(null);
    setBusy(true);
    try {
      if (!proof || !content) throw new Error("Choose both files");
      const r = await checkProof(await proof.text(), new Uint8Array(await content.arrayBuffer()));
      setRes({ ...r, record: r.content && r.ref ? await vault.checkProof(r.ref).catch(() => null) : null });
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Could not check it");
    } finally {
      setBusy(false);
    }
  }
  const said = res && verdict(res);
  return (
    <details className="card">
      <summary>Check a proof file</summary>
      <form className="stack" aria-label="Check a proof file" onSubmit={check} style={{ marginTop: 12 }}>
        <p className="small muted">For a proof file you made, or one that someone gave you with the original content. Both files stay on your device; only the stamp&apos;s number and fingerprint are looked up in Agora&apos;s record.</p>
        <div className="field"><label htmlFor="pc-proof">Proof file</label><input id="pc-proof" name="proof" type="file" accept="application/json,.json" /></div>
        <div className="field"><label htmlFor="pc-content">Original content</label><input id="pc-content" name="content" type="file" /></div>
        {err && <p role="alert" className="alert alert-error">{err}</p>}
        {said && <p role="status" className={`alert ${said.ok ? "" : "alert-error"}`}>{said.text}</p>}
        <div><button className="btn btn-sm" disabled={busy}>{busy ? "Checking…" : "Check"}</button></div>
      </form>
    </details>
  );
}
