"use client";
import { useState } from "react";
import { humanhand, type Lookup } from "@/lib/api/humanhand";
import { checkExport, MAX_FILE_BYTES, type LocalCheck } from "@/lib/humanhand/verify";
import { formatAbsolute, formatDay } from "@/lib/format";

type Result = { local: LocalCheck; server: Lookup | null };

/** The signature, public key and separate timestamp in the file are the ones Agora made. */
function agorasOwn(local: LocalCheck, server: Lookup): boolean {
  if (!server.signature_ok || local.publicKey !== server.public_key || local.badTimestamp) return false;
  if (!local.timestamp) return true;
  if (!server.timestamp) return server.has_timestamp; // made, but it cannot be compared right now
  return local.timestamp.at === server.timestamp.at && local.timestamp.entry_hash === server.timestamp.entry_hash;
}

export function verdict({ local, server }: Result): { title: string; detail: string; good: boolean } {
  if (!local.readable) return { good: false, title: "This file cannot be checked", detail: `${local.problems.join(" ")} Choose the file that was downloaded as "Verifiable record file".` };
  if (!local.ok) return { good: false, title: "Changed since it was sealed", detail: local.problems.join(" ") };
  if (!server || !(server.known || server.signature_ok)) return { good: false, title: "Not recognised", detail: "The file agrees with itself, but Agora has no record of sealing it. Treat it as unverified." };
  if (!agorasOwn(local, server)) return { good: false, title: "Changed since it was sealed", detail: "The signature or the timestamp in the file is not the one Agora made." };
  return { good: true, title: "Unchanged since it was sealed", detail: server.sealed_at ? `Agora sealed this record on ${formatAbsolute(server.sealed_at)}.` : "It carries Agora's signature." };
}

/** Paste or choose a record file. It is checked on this device; only its fingerprint and signature are sent. */
export function VerifyPanel({ lookup = humanhand.lookup }: { lookup?: typeof humanhand.lookup }) {
  const [text, setText] = useState("");
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const check = async (raw: string) => {
    setBusy(true);
    setError("");
    setResult(null);
    try {
      const local = await checkExport(raw);
      const server = local.ok ? await lookup(local.contentSha256, local.signature) : null;
      setResult({ local, server });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not check it.");
    } finally {
      setBusy(false);
    }
  };
  const v = result && verdict(result);
  const body = result?.local.body;
  return (
    <div className="stack">
      <form className="stack card" aria-label="Check a record file" onSubmit={(e) => { e.preventDefault(); void check(text); }}>
        <label className="field">
          <span>Choose the record file</span>
          <input type="file" accept=".json,application/json" onChange={async (e) => {
            const file = e.currentTarget.files?.[0];
            if (file && file.size > MAX_FILE_BYTES) { setResult(null); setError("This file is too large to be a record file."); return; }
            if (file) await check(await file.text());
          }} />
        </label>
        <label className="field">
          <span>Or paste its contents</span>
          <textarea rows={6} value={text} onChange={(e) => setText(e.target.value)} spellCheck={false} />
        </label>
        <p className="small">The file is checked here on your device. Only its fingerprint and signature are sent to Agora.</p>
        <div className="row"><button type="submit" className="btn btn-primary" disabled={busy || !text.trim()}>{busy ? "Checking…" : "Check it"}</button></div>
      </form>
      {error && <p role="alert" className="alert alert-error">{error}</p>}
      {v && result && (
        <section className="card stack" role="status" aria-label="Result">
          <h2>{v.title}</h2>
          <p>{v.detail}</p>
          {v.good && <p className="small">This shows that the record was not altered. It does not show that what people wrote in it is true, and it is not a legal opinion.</p>}
          {result.server?.superseded && <p className="notice">A newer version of this record has since been sealed.</p>}
          {v.good && body && (
            <>
              <h3>{body.title}{body.version > 1 ? ` (version ${body.version})` : ""}</h3>
              <ul>
                {body.contributions.map((c) => {
                  const o = result.local.openings[String(c.n)];
                  return <li key={c.n}><strong>{o?.name ?? "Name removed"}</strong>: {c.category_label}, {formatDay(`${c.happened_at}T12:00:00`)}. {o?.summary}{o?.evidence?.some((e) => e?.label) ? ` Evidence: ${o.evidence.flatMap((e) => (e?.label ? [e.label] : [])).join(", ")}.` : ""}</li>;
                })}
                {body.ai_involvement.map((a, i) => <li key={`ai${i}`}>AI use: <strong>{a.agent_or_model}</strong> ({a.tasks.join(", ") || "tasks not listed"})</li>)}
              </ul>
              {result.local.withheld > 0 && <p className="small">{result.local.withheld} detail(s) were left out of this copy (private links or removed accounts). What is shown still matches the seal.</p>}
            </>
          )}
        </section>
      )}
    </div>
  );
}
