"use client";
// An admin's key pair. The private half is made and stays here: it is shown once, to save as a file.
import { useId, useState } from "react";
import { CopyBox, Problem } from "./Parts";
import { looksLikePublicKey, newAgeKey, type AgeKey } from "./agekey";

export interface KeyChoice { publicKey: string; ready: boolean; why: string }
const NONE = "Make a key or paste your public key";
const UNSAVED = "Save the private key and tick the box";

export function KeyMaker({ onChange }: { onChange: (k: KeyChoice) => void }) {
  const id = useId();
  const [made, setMade] = useState<AgeKey | null>(null);
  const [saved, setSaved] = useState(false);
  const [pasted, setPasted] = useState("");
  const [err, setErr] = useState<string | null>(null);

  async function make() {
    try {
      const k = await newAgeKey();
      setMade(k); setSaved(false); setErr(null); setPasted("");
      onChange({ publicKey: k.publicKey, ready: false, why: UNSAVED });
    } catch {
      setErr("This browser cannot make the key. Make one with the age program (age-keygen) and paste the public key.");
    }
  }
  function paste(v: string) {
    setPasted(v);
    setMade(null);
    const ok = looksLikePublicKey(v);
    const secret = /AGE-SECRET-KEY/i.test(v);
    setErr(secret ? "That is a private key. Never paste it anywhere; paste the public key (age1...)." : v && !ok ? "That does not look like a public key (age1...)." : null);
    onChange({ publicKey: ok ? v.trim() : "", ready: ok, why: ok ? "" : NONE });
  }
  return (
    <div className="stack">
      <p className="small">The server locks its passwords and disk key so that only the group&rsquo;s admins can open them. That needs a key pair of yours. Agora only gets the public half.</p>
      {!made ? (
        <>
          <div><button type="button" className="btn btn-primary" onClick={make}>Make my key in this browser</button></div>
          <div className="field">
            <label htmlFor={`${id}-pub`}>Or paste a public key you already have</label>
            <input id={`${id}-pub`} value={pasted} onChange={(ev) => paste(ev.target.value)} autoComplete="off" spellCheck={false} aria-describedby={`${id}-h`} />
            <span id={`${id}-h`} className="hint">It starts with age1.</span>
          </div>
        </>
      ) : (
        <>
          <CopyBox label="Your private key. Shown once: save it now" fileName="agora-workspace-key.txt"
            text={`# Agora workspace key. Keep it private.\n# public key: ${made.publicKey}\n${made.privateKey}\n`} />
          <label className="check">
            <input type="checkbox" checked={saved} onChange={(ev) => { setSaved(ev.target.checked); onChange({ publicKey: made.publicKey, ready: ev.target.checked, why: ev.target.checked ? "" : UNSAVED }); }} />
            <span>I saved my private key in a safe place. If every admin loses theirs, nobody can open the server&rsquo;s disk again, and Agora cannot help.</span>
          </label>
          <div><button type="button" className="btn btn-sm btn-ghost" onClick={() => { setMade(null); onChange({ publicKey: "", ready: false, why: NONE }); }}>Use another key</button></div>
        </>
      )}
      <Problem text={err} />
    </div>
  );
}
