"use client";
import { useId, useState } from "react";
import { MIN_PASSPHRASE, strengthOf, suggestPassphrase, type Strength } from "@/lib/securemsg/kdf";

const TEXT: Record<Strength, [string, number]> = {
  short: [`At least ${MIN_PASSPHRASE} characters`, 15], weak: ["Easy to guess: add more words", 35], fair: ["Fair: one or two more words make it strong", 65], strong: ["Strong", 100],
};
export interface Passphrase { value: string; problem: string | null }

/** Two fields, a strength guide and a "make one for me". Reports the value and what is wrong with it, if anything. */
export function PassphraseFields({ label = `Passphrase (at least ${MIN_PASSPHRASE} characters)`, onChange }: { label?: string; onChange: (p: Passphrase) => void }) {
  const id = useId();
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  const [show, setShow] = useState(false);
  const s = strengthOf(a);
  function set(x: string, y: string) {
    setA(x);
    setB(y);
    const problem = x.length < MIN_PASSPHRASE ? `Use a passphrase of at least ${MIN_PASSPHRASE} characters.` : strengthOf(x) === "weak" ? "This passphrase is easy to guess. Add more words." : x !== y ? "The passphrases do not match." : null;
    onChange({ value: x, problem });
  }
  return (
    <>
      <div className="field">
        <label htmlFor={`${id}-1`}>{label}</label>
        <input id={`${id}-1`} type={show ? "text" : "password"} autoComplete="new-password" spellCheck={false} autoCapitalize="off" required value={a} aria-describedby={`${id}-s`} onChange={(e) => set(e.target.value, b)} />
        <div className="sm-meter" data-s={s} aria-hidden="true"><span style={{ width: `${a ? TEXT[s][1] : 0}%` }} /></div>
        <span id={`${id}-s`} className="hint" aria-live="polite">{a ? TEXT[s][0] : "Several unrelated words work well. Do not reuse your Agora password."}</span>
      </div>
      <div className="field">
        <label htmlFor={`${id}-2`}>Passphrase again</label>
        <input id={`${id}-2`} type={show ? "text" : "password"} autoComplete="new-password" spellCheck={false} autoCapitalize="off" required value={b} onChange={(e) => set(a, e.target.value)} />
      </div>
      <div className="row">
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => { const p = suggestPassphrase(); setShow(true); set(p, p); }}>Make one for me</button>
        <button type="button" className="btn btn-sm btn-ghost" aria-pressed={show} onClick={() => setShow((v) => !v)}>{show ? "Hide" : "Show"}</button>
      </div>
      {show && a && <p className="small">Write it down or keep it in a password manager now. Nobody can recover it for you.</p>}
    </>
  );
}
