"use client";
import { useId, useState, type ReactNode } from "react";
import { sha256Hex } from "@/lib/browserCrypto";
import type { Rulebook } from "./client";
import { ruleLines, sentence } from "./words";

export const LIST = { listStyle: "none", padding: 0, margin: 0 } as const;
const errText = (e: unknown) => (e instanceof Error ? sentence(e.message) : "Something went wrong. Try again.");

export function Problem({ text }: { text: string | null }) {
  return text ? <p role="alert" className="alert alert-error">{text}</p> : null;
}

/** Runs one action at a time and keeps its error for the screen. */
export function useAction(after?: () => void) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function act(fn: () => Promise<unknown>): Promise<boolean> {
    setBusy(true);
    setError(null);
    try {
      await fn();
      return true;
    } catch (e) {
      setError(errText(e));
      return false;
    } finally {
      setBusy(false);
      after?.();  // also after a refusal: it often means that something changed meanwhile
    }
  }
  return { busy, error, setError, act };
}

export function Part({ title, children, actions }: { title: string; children: ReactNode; actions?: ReactNode }) {
  const id = useId();
  return (
    <section className="card stack" aria-labelledby={id}>
      <div className="spread"><h2 id={id}>{title}</h2>{actions}</div>
      {children}
    </section>
  );
}

export function RulesView({ rules }: { rules: Rulebook }) {
  return <dl className="kv">{ruleLines(rules).map((l) => <div key={l.q}><dt>{l.q}</dt><dd style={{ overflowWrap: "anywhere" }}>{l.a}</dd></div>)}</dl>;
}

export function Fingerprint({ value, label = "File fingerprint" }: { value: string; label?: string }) {
  return (
    <details className="small">
      <summary>{label}: <code>{value.slice(0, 12)}…</code></summary>
      <code style={{ overflowWrap: "anywhere" }}>{value}</code>
    </details>
  );
}

const TOO_BIG = 1024 * 1024 * 1024;

/** A file's fingerprint, worked out in this browser. The file itself is never sent. Files too big for a browser can be
 * measured with the computer's own tool. */
export function FileFingerprintField({ label, value, onChange }: { label: string; value: string; onChange: (sha256: string) => void }) {
  const id = useId();
  const [note, setNote] = useState<string | null>(null);
  const [bad, setBad] = useState<string | null>(null);
  async function pick(f: File | undefined) {
    onChange("");
    setBad(null);
    setNote(null);
    if (!f) return;
    if (f.size > TOO_BIG) return setBad("This file is too big for the browser. Use the second way below.");
    setNote(`Reading ${f.name}…`);
    try {
      onChange(await sha256Hex(f));
      setNote(`Fingerprint of ${f.name} is ready.`);
    } catch {
      setNote(null);
      setBad("This file could not be read. Use the second way below.");
    }
  }
  return (
    <div className="stack">
      <div className="field">
        <label htmlFor={`${id}-file`}>{label}</label>
        <input id={`${id}-file`} type="file" aria-describedby={`${id}-hint`} onChange={(e) => void pick(e.target.files?.[0])} />
        <span className="hint" id={`${id}-hint`}>The file stays on your device. Only its fingerprint, a code that changes when the file changes, is sent.</span>
      </div>
      <p className="small" role="status">{note}</p>
      <Problem text={bad} />
      <details>
        <summary className="small">The file is very big or on another computer</summary>
        <div className="field" style={{ marginTop: 8 }}>
          <label htmlFor={`${id}-hex`}>SHA-256 fingerprint</label>
          <input id={`${id}-hex`} type="text" value={value} spellCheck={false} autoComplete="off" aria-describedby={`${id}-how`}
            onChange={(e) => { setNote(null); onChange(e.target.value.trim().toLowerCase()); }} />
          <span className="hint" id={`${id}-how`}>Run <code>shasum -a 256 file</code> on a Mac or <code>sha256sum file</code> on Linux, and copy the first 64 characters.</span>
        </div>
      </details>
    </div>
  );
}
export const isFingerprint = (s: string) => /^[0-9a-f]{64}$/.test(s);
