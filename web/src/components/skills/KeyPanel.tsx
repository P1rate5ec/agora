"use client";
import { useId, useState, type FormEvent } from "react";
import { problem, signedSkills, type MemberKey } from "@/lib/api/signedskills";
import { readableKeyId } from "@/lib/signedskills/canonical";
import { createKey, forgetKey, MIN_PASSPHRASE, parseBackup, proveKey, saveKey } from "@/lib/signedskills/keys";
import { formatDay } from "@/lib/format";
import { ConfirmButton } from "@/components/Confirm";
import { downloadJson } from "@/components/vault/download";
import { Async } from "@/components/ui";
import { toast } from "@/components/kit";
import { Problem, useAction, useMyKey, type KeyState } from "./shared";

const RETIRED: Record<MemberKey["retired_reason"], string> = {
  "": "In use", replaced: "Replaced. What it signed still counts.", stopped: "Retired. What it signed still counts.", compromised: "Reported as stolen. Nothing it signed counts.",
};

function CreateForm({ k, onDone, iterations }: { k: KeyState; onDone: () => void; iterations?: number }) {
  const id = useId();
  const { busy, err, reauth, run, setErr } = useAction();
  const [ack, setAck] = useState(false);
  const replacing = !!k.me.public_key;
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    const pass = String(fd.get("pass1") ?? "");
    if (pass !== String(fd.get("pass2") ?? "")) { setErr("The two passphrases are not the same."); return; }
    void run(async () => {
      const { key, proof } = await createKey(k.me.user_id, pass, iterations);
      try { await signedSkills.registerKey(key.public_key, proof); } catch (e1) {
        // The answer may have been lost on the way back: if the account uses the new key now, go on and keep it.
        const now = await signedSkills.myKey().catch(() => null);
        if (now?.public_key !== key.public_key) throw e1;
      }
      try { await saveKey(k.me.user_id, key); } catch (e2) {
        downloadJson("agora-signing-key.json", key);  // the account uses it now: do not lose the only copy
        throw new Error(`This browser could not keep the key (${problem(e2)}). It was downloaded instead: restore it from that file.`);
      }
      toast("Signing key ready");
      onDone();
    });
  }
  return (
    <form className="stack" onSubmit={submit} aria-label={replacing ? "Make a new signing key" : "Create a signing key"}>
      {replacing && (
        <label className="check"><input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} /> Replace my signing key. Skills I signed before stay valid.</label>
      )}
      <div className="field">
        <label htmlFor={`${id}-1`}>Passphrase ({MIN_PASSPHRASE} characters or more)</label>
        <input id={`${id}-1`} name="pass1" type="password" minLength={MIN_PASSPHRASE} required autoComplete="new-password" />
        <span className="hint">You type it each time you sign. Agora never sees it and cannot reset it.</span>
      </div>
      <div className="field">
        <label htmlFor={`${id}-2`}>Repeat the passphrase</label>
        <input id={`${id}-2`} name="pass2" type="password" minLength={MIN_PASSPHRASE} required autoComplete="new-password" />
      </div>
      <Problem err={err} reauth={reauth} />
      <div><button className="btn btn-primary" disabled={busy || (replacing && !ack)}>{busy ? "Making the key…" : replacing ? "Make a new key" : "Create signing key"}</button></div>
    </form>
  );
}

function RestoreForm({ k, onDone }: { k: KeyState; onDone: () => void }) {
  const id = useId();
  const { busy, err, reauth, run } = useAction();
  const [file, setFile] = useState<File | null>(null);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    void run(async () => {
      if (!file?.size) throw new Error("Choose your backup file.");
      const key = parseBackup(await file.text());
      const proof = await proveKey(key, String(fd.get("pass") ?? ""), k.me.user_id);
      if (key.public_key !== k.me.public_key) {
        if (k.me.history.some((h) => h.public_key === key.public_key)) throw new Error("This backup holds an earlier key that is no longer in use.");
        if (k.me.public_key) throw new Error("This backup holds a different key from the one your account uses.");
        await signedSkills.registerKey(key.public_key, proof);
      }
      await saveKey(k.me.user_id, key);
      toast("Signing key restored");
      onDone();
    });
  }
  return (
    <form className="stack" onSubmit={submit} aria-label="Restore a signing key">
      <div className="field"><label htmlFor={`${id}-f`}>Backup file</label><input id={`${id}-f`} type="file" accept="application/json,.json" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></div>
      <div className="field"><label htmlFor={`${id}-p`}>Its passphrase</label><input id={`${id}-p`} name="pass" type="password" required autoComplete="current-password" /></div>
      <Problem err={err} reauth={reauth} />
      <div><button className="btn" disabled={busy}>{busy ? "Restoring…" : "Restore key"}</button></div>
    </form>
  );
}

function CurrentKey({ k, onDone }: { k: KeyState; onDone: () => void }) {
  const { err, run } = useAction();
  return (
    <div className="stack">
      <p style={{ margin: 0 }}>Your signing key is in this browser, locked with your passphrase. Its number is <code>{readableKeyId(k.me.key_id!)}</code>.</p>
      <p className="notice" role="note">Keep a backup. If this browser loses the key and you have no backup, you need a new one.</p>
      <Problem err={err} />
      <div className="row">
        <button type="button" className="btn btn-primary btn-sm" onClick={() => downloadJson("agora-signing-key.json", k.local)}>Download backup</button>
        <ConfirmButton label="Remove from this browser" yesLabel="Remove" question="Remove the key from this browser? Do this only if you have a backup."
          onConfirm={() => run(async () => { await forgetKey(k.me.user_id); onDone(); })} />
      </div>
    </div>
  );
}

function History({ k, onDone }: { k: KeyState; onDone: () => void }) {
  const { err, run } = useAction();
  if (!k.me.history.length) return null;
  const stolen = (h: MemberKey) => run(async () => {
    const { withdrawn } = await signedSkills.retireKey(true, h.key_id);
    toast(withdrawn ? `Key reported. ${withdrawn} ${withdrawn === 1 ? "skill was" : "skills were"} withdrawn.` : "Key reported");
    onDone();
  });
  return (
    <section className="card stack" aria-labelledby="keys-h">
      <h2 id="keys-h">My keys</h2>
      <Problem err={err} />
      <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }}>
        {k.me.history.map((h) => (
          <li key={h.key_id} className="stack" style={{ gap: 6 }}>
            <div><code>{readableKeyId(h.key_id)}</code> <span className="small muted">made {formatDay(h.created_at)}{h.retired_at && `, until ${formatDay(h.retired_at)}`}</span></div>
            <span className="small">{RETIRED[h.retired_reason]}</span>
            {h.retired_reason !== "compromised" && (
              <div className="row">
                {!h.retired_at && <ConfirmButton danger={false} label="Stop using it" yesLabel="Stop using it" question="Stop using this key? What it signed stays valid. You need a new key to sign again."
                  onConfirm={() => run(async () => { await signedSkills.retireKey(false); toast("Key retired"); onDone(); })} />}
                <ConfirmButton label="Report as stolen" yesLabel="Report and withdraw" onConfirm={() => stolen(h)}
                  question="Did someone else get this key? Every skill it signed is withdrawn at once and its endorsements are removed. This cannot be undone." />
              </div>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Create, back up, restore, replace and retire the member's signing key. */
export function KeyPanel({ iterations }: { iterations?: number }) {
  const state = useMyKey();
  return (
    <Async state={state} skeletonCount={1}>
      {(k) => (
        <div>
          <section className="card stack" aria-labelledby="key-h">
            <h2 id="key-h">Signing key</h2>
            {k.ready ? <CurrentKey k={k} onDone={state.reload} /> : (
              <>
                <p style={{ margin: 0 }}>{k.me.public_key
                  ? "Your account has a signing key, but it is not in this browser. Restore it from your backup, or make a new one."
                  : "You sign skills with your own key. It is made here in your browser and never leaves it unlocked."}</p>
                {!k.me.expert.verified && <p className="notice" role="note">Signing is for verified experts. Connect ORCID and import your publications in your profile first; you can make the key already.</p>}
                {k.me.public_key ? <RestoreForm k={k} onDone={state.reload} /> : <CreateForm k={k} onDone={state.reload} iterations={iterations} />}
                <details><summary>{k.me.public_key ? "I have no backup: make a new key" : "Restore from a backup file"}</summary>
                  <div style={{ marginTop: 12 }}>{k.me.public_key ? <CreateForm k={k} onDone={state.reload} iterations={iterations} /> : <RestoreForm k={k} onDone={state.reload} />}</div>
                </details>
              </>
            )}
            {k.ready && <details><summary>Replace this key</summary><div style={{ marginTop: 12 }}><CreateForm k={k} onDone={state.reload} iterations={iterations} /></div></details>}
          </section>
          <History k={k} onDone={state.reload} />
        </div>
      )}
    </Async>
  );
}
