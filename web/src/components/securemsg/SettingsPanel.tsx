"use client";
import { useState, type FormEvent } from "react";
import type { SecureDevice } from "@/lib/securemsg/client";
import { formatDay } from "@/lib/format";
import { Select } from "@/components/kit/Select";
import { PassphraseFields, type Passphrase } from "./PassphraseFields";
import { PaneHead, Problem, saveFile, useAction, useDevice } from "./bits";

const EMPTY: Passphrase = { value: "", problem: "Choose a passphrase." };
export const IDLE_CHOICES = [5, 15, 60, 240];

export function SettingsPanel({ device, onBack, onNote }: { device: SecureDevice; onBack: () => void; onNote: (t: string) => void }) {
  useDevice(device);
  const lock = useAction();
  return (
    <section className="stack" aria-label="Secure messages settings">
      <PaneHead title="Backup and settings" onBack={onBack} />
      <Backup device={device} onNote={onNote} />
      <div className="sm-section">
        <h3>Lock</h3>
        <div className="field"><label htmlFor="sm-idle">Lock when I do nothing for</label>
          <Select id="sm-idle" value={String(device.state.prefs.idle_minutes)} onChange={(v) => void lock.run(() => device.setIdleMinutes(Number(v)))}
            options={IDLE_CHOICES.map((m) => ({ value: String(m), label: m < 60 ? `${m} minutes` : `${m / 60} hour${m === 60 ? "" : "s"}` }))} /></div>
        <Problem error={lock.error} />
      </div>
      <ChangePassphrase device={device} onNote={onNote} />
      {device.state.pgp && <ExportKey device={device} />}
    </section>
  );
}

function Backup({ device, onNote }: { device: SecureDevice; onNote: (t: string) => void }) {
  const [pass, setPass] = useState<Passphrase>(EMPTY);
  const { busy, error, run, setError } = useAction();
  const at = device.state.backup_at;
  function make(e: FormEvent) {
    e.preventDefault();
    if (pass.problem) { setError(pass.problem); return; }
    void run(async () => {
      saveFile(`agora-secure-messages-${new Date().toISOString().slice(0, 10)}.agorabackup`, await device.backup(pass.value), "application/json");
      onNote("Backup saved. Keep the file and its passphrase in different places.");
    });
  }
  return (
    <form className="sm-section" onSubmit={make} aria-label="Make a backup">
      <h3>Backup</h3>
      <p className="small">One encrypted file with your keys, contacts and messages. Without it, losing this browser means losing your messages. Disappearing messages are not included.</p>
      <p className="small muted">{at ? `Last backup ${formatDay(at)}. Newer messages are not in it.` : "You have not made a backup yet."}</p>
      <PassphraseFields label="Passphrase for the backup file" onChange={setPass} />
      <p className="small muted">Anyone with the file and this passphrase can read your messages and write as you.</p>
      <Problem error={error} />
      <div><button className="btn btn-primary" disabled={busy}>{busy ? "Making the backup…" : "Save backup file"}</button></div>
    </form>
  );
}

function ChangePassphrase({ device, onNote }: { device: SecureDevice; onNote: (t: string) => void }) {
  const [pass, setPass] = useState<Passphrase>(EMPTY);
  const [round, setRound] = useState(0);
  const { busy, error, run, setError } = useAction();
  function change(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const old = String(new FormData(e.currentTarget).get("old") ?? "");
    if (pass.problem) { setError(pass.problem); return; }
    void run(async () => { await device.changePassphrase(old, pass.value); setPass(EMPTY); setRound((n) => n + 1); onNote("Passphrase changed. Backups you made before still open with their own passphrase."); });
  }
  return (
    <details className="sm-section">
      <summary>Change the passphrase of this device</summary>
      <form key={round} className="stack" onSubmit={change} aria-label="Change passphrase">
        <div className="field"><label htmlFor="sm-old">Current passphrase</label><input id="sm-old" name="old" type="password" autoComplete="current-password" required /></div>
        <PassphraseFields label="New passphrase" onChange={setPass} />
        <Problem error={error} />
        <div><button className="btn" disabled={busy}>{busy ? "Changing…" : "Change passphrase"}</button></div>
      </form>
    </details>
  );
}

function ExportKey({ device }: { device: SecureDevice }) {
  const [pass, setPass] = useState<Passphrase>(EMPTY);
  const { busy, error, run, setError } = useAction();
  function save(e: FormEvent) {
    e.preventDefault();
    if (pass.problem) { setError(pass.problem); return; }
    void run(async () => saveFile("agora-secure-key.asc", await device.exportKey(pass.value), "text/plain"));
  }
  return (
    <details className="sm-section">
      <summary>Export only the OpenPGP key</summary>
      <form className="stack" onSubmit={save} aria-label="Export OpenPGP key">
        <p className="small">For looking at your key in another OpenPGP program. This is not a backup: it has no messages or contacts.</p>
        <PassphraseFields label="Passphrase for the key file" onChange={setPass} />
        <Problem error={error} />
        <div><button className="btn" disabled={busy}>{busy ? "Locking the key…" : "Save key file"}</button></div>
      </form>
    </details>
  );
}
