"use client";
import { useId, useState } from "react";
import { Glyph } from "@/components/Glyph";
import { ErrorLine, Field, FilePick, State, type HashedFile } from "@/components/evidence/parts";
import s from "@/components/evidence/evidence.module.css";
import { seals } from "@/lib/api/seals";
import { BLINDED, checkProofs, readProofs, type CheckState, type ProofFile, type ProofResult } from "@/lib/evidence/proof";
import { formatAbsolute } from "@/lib/format";
import { useApi } from "@/lib/useApi";

const TONE = { ok: "ok", bad: "bad", unknown: "quiet" } as const;
const GLYPH = { ok: "done", bad: "mistake", unknown: "question" } as const;
const WORD: Record<CheckState, string> = { ok: "Good", bad: "Problem", unknown: "Not sure" };

export function ProofChecks({ result }: { result: ProofResult }) {
  const head = result.verdict === "ok" ? "The file matches the seal" : result.verdict === "bad" ? "This does not check out" : "Not fully checked";
  return (
    <section className="card stack" aria-label="Result" role="status">
      <h2 className="flush"><State tone={TONE[result.verdict]} k={GLYPH[result.verdict]}>{head}</State></h2>
      {result.verdict === "ok" && <p className="flush">This exact content was sealed on Agora on {formatAbsolute(result.sealedAt)}. That shows it existed by then. It does not show who made it or who owns it.</p>}
      <ul className={s.list}>
        {result.checks.map((c) => <li key={c.id}><State tone={TONE[c.state]} k={GLYPH[c.state]}>{WORD[c.state]}</State> <span className="small">{c.text}</span></li>)}
      </ul>
    </section>
  );
}

/** Checks a file against a downloaded proof, entirely in the browser. */
export function CheckProof() {
  const id = useId();
  const keys = useApi(() => seals.keys(), [], { key: ["seals", "keys"] });
  const [proof, setProof] = useState<{ name: string; data: ProofFile[] } | null>(null);
  const [file, setFile] = useState<HashedFile | null>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const load = async (f: File | undefined) => {
    if (!f) return;
    setProof(null);
    setError(null);
    try { setProof({ name: f.name, data: readProofs(await f.text()) }); } catch (e) { setError(e instanceof Error ? e.message : "This file could not be read."); }
  };
  const needsCode = !!proof?.data.some((p) => p.blinding?.commit_alg === BLINDED && !p.blinding.salt);
  const known = keys.data ? keys.data.keys.map((k) => k.public_key) : null;
  return (
    <div className="stack">
      <p className={s.lead}><Glyph k="private" size="sm" /> Both files are read here, in your browser. Nothing is uploaded. Once the page is open this also works without a connection.</p>
      <div className={s.two}>
        <div className={s.file}>
          <span className={s.legend} id={`${id}-l`}>1. Proof file</span>
          <input id={id} type="file" accept="application/json,.json" className="sr-only" aria-labelledby={`${id}-l`} onChange={(e) => { void load(e.target.files?.[0]); e.target.value = ""; }} />
          <label htmlFor={id} className="btn btn-sm">{proof ? "Choose another proof" : "Choose the proof"}</label>
          <span className="small" role="status">{proof ? <><span className={s.fileName}>{proof.name}</span> <State tone="ok" k="done">read</State></> : "The .json file someone downloaded from a seal or a record."}</span>
        </div>
        <FilePick label="2. The original file" value={file} onChange={setFile} hint="Exactly the file that was sealed, not a newer version or an export." />
      </div>
      <ErrorLine text={error} />
      {needsCode && <Field id="proof-code" label="Secret code" hint="This seal is private and the code is not in the file. Ask the person who sealed it.">
        <input id="proof-code" type="text" autoComplete="off" spellCheck={false} value={code} onChange={(e) => setCode(e.target.value)} aria-describedby="proof-code-hint" /></Field>}
      {proof && (file || needsCode) && <ProofChecks result={checkProofs(proof.data, file?.sha256 ?? null, known, code)} />}
      {proof && !file && !needsCode && <p className="small muted">Now choose the original file.</p>}
    </div>
  );
}
