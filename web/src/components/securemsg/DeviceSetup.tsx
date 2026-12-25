"use client";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { securemsg, type SecureConfig, type Suite } from "@/lib/api/securemsg";
import type { SecureDevice } from "@/lib/securemsg/client";
import type { ImportPreview } from "@/lib/securemsg/pgp";
import { formatDay } from "@/lib/format";
import { Glyph } from "@/components/Glyph";
import { ConfirmButton } from "@/components/Confirm";
import { Skeleton } from "@/components/kit";
import { SegmentedControl } from "@/components/kit/Controls";
import { Select } from "@/components/kit/Select";
import { Fingerprint, Problem, useAction } from "./bits";
import { PassphraseFields, type Passphrase } from "./PassphraseFields";

/** The crypto (keys, OpenPGP, post-quantum) loads when the member creates or unlocks keys, not with the screen. */
const crypto = () => import("@/lib/securemsg/client");
const enroll = () => import("@/lib/securemsg/enroll");
const old = () => import("@/lib/securemsg/localStore");

export const MODE_LABELS: Record<Suite, string> = {
  openpgp: "Standard (OpenPGP)",
  "agora-e2e/v1": "Post-quantum (preview)",
};
type Ready = (d: SecureDevice, note?: string) => void;
const EMPTY: Passphrase = { value: "", problem: "Choose a passphrase." };

/** Make this browser a secure-messages device, or unlock it. Keys are made here; only public keys are sent. */
export function DeviceSetup({ userId, config, onReady }: { userId: string; config: SecureConfig; onReady: Ready }) {
  const [saved, setSaved] = useState<{ device_id: string; old: boolean } | null | undefined>(undefined);
  const [error, setError] = useState<unknown>(null);
  const [round, setRound] = useState(0);
  // After trouble, look again at what is stored here: a set-up that was cut short goes on from the unlock screen.
  const [trouble, setTrouble] = useState<unknown>(null);
  const onTrouble = useCallback((e: unknown) => { setTrouble(e); setRound((n) => n + 1); }, []);
  useEffect(() => {
    let alive = true;
    void (async () => {
      try {
        const now = await (await enroll()).savedDevice(userId);
        const before = now ? null : (await old()).oldRecord(userId);
        if (alive) setSaved(now ? { device_id: now.device_id, old: false } : before ? { device_id: before.device_id, old: true } : null);
      } catch (e) {
        if (alive) { setError(e); setSaved(null); }
      }
    })();
    return () => { alive = false; };
  }, [userId, round]);
  if (saved === undefined) return <Skeleton variant="card" count={1} label="Loading secure messages" />;
  if (saved) return <Unlock userId={userId} saved={saved} earlier={trouble} waitHours={config.recovery_wait_hours} onReady={onReady} onTrouble={onTrouble} onForgotten={() => { setTrouble(null); setSaved(null); }} />;
  return <><Problem error={error} /><SetUp userId={userId} config={config} onReady={onReady} onTrouble={onTrouble} /></>;
}

/** Set-up may have stopped half-way, or turn out to be done already: then the unlock screen takes over and shows why. */
const watched = (p: Promise<unknown>, onTrouble: (e: unknown) => void) => p.catch((e: unknown) => { onTrouble(e); throw e; });

function Unlock({ userId, saved, earlier, waitHours, onReady, onTrouble, onForgotten }: {
  userId: string; saved: { device_id: string; old: boolean }; earlier: unknown; waitHours: number; onReady: Ready; onTrouble: (e: unknown) => void; onForgotten: () => void;
}) {
  const { busy, error, run } = useAction();
  function unlock(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const pass = String(new FormData(e.currentTarget).get("pass") ?? "");
    void run(async () => {
      const { SecureDevice } = await crypto();
      if (saved.old) {
        const { vault } = await (await old()).moveOldRecord(securemsg, userId, pass);
        onReady(new SecureDevice(securemsg, vault), "Your keys and messages now use stronger protection on this device. People you had verified need to be compared once more.");
        return;
      }
      const d = await SecureDevice.unlock(securemsg, userId, pass).catch(async (e: unknown) => {
        if (!(await (await enroll()).savedDevice(userId))) onTrouble(e); // Agora refused the key, so it is gone from here
        throw e;
      });
      void d.rotateIfDue().catch(() => false);
      onReady(d);
    });
  }
  function forget() {
    return run(async () => {
      if (saved.device_id) await securemsg.revoke(saved.device_id).catch(() => undefined);
      if (saved.old) (await old()).forgetOldRecord(userId); else await (await import("@/lib/securemsg/vault")).Vault.erase(userId);
      onForgotten();
    }).then(() => undefined);
  }
  return (
    <form className="card stack sm-card" onSubmit={unlock} aria-label="Unlock secure messages">
      <h2><Glyph k="key" /> Unlock this device</h2>
      <p className="small muted">Your keys and messages on this device are locked with your passphrase. Agora does not have it and cannot reset it.</p>
      <div className="field"><label htmlFor="sm-pass">Passphrase</label><input id="sm-pass" name="pass" type="password" autoComplete="current-password" required autoFocus /></div>
      <Problem error={error ?? (busy ? null : earlier)} />
      <div><button className="btn btn-primary" disabled={busy}>{busy ? "Unlocking…" : "Unlock"}</button></div>
      <details>
        <summary className="small">I forgot my passphrase</summary>
        <div className="stack">
          <p className="small">Nobody can open these messages without it. If you made a backup, remove this device and restore the backup: that works at once.
            Without one you can start again with new keys. Unless another device of yours approves them, they work after {waitHours} hours, so nobody else can do this in your name unnoticed. The people you write to will be told that your keys changed.</p>
          <div><ConfirmButton label="Remove this device" disabled={busy} yesLabel="Remove" question="Remove this device? Messages stored on it are deleted and cannot be recovered without a backup." onConfirm={forget} /></div>
        </div>
      </details>
    </form>
  );
}

type Way = "new" | "restore" | "own";
function SetUp({ userId, config, onReady, onTrouble }: { userId: string; config: SecureConfig; onReady: Ready; onTrouble: (e: unknown) => void }) {
  const [way, setWay] = useState<Way>("new");
  return (
    <section className="card stack sm-card" aria-label="Set up secure messages">
      <h2><Glyph k="key" /> Set up secure messages on this device</h2>
      <SegmentedControl label="How do you want to start?" value={way} onChange={(v) => setWay(v as Way)}
        options={[{ value: "new", label: "New keys" }, { value: "restore", label: "Backup" }, { value: "own", label: "My PGP key" }]} />
      {way === "new" && <NewKeys userId={userId} config={config} onReady={onReady} onTrouble={onTrouble} />}
      {way === "restore" && <Restore userId={userId} onReady={onReady} />}
      {way === "own" && <OwnKey userId={userId} onReady={onReady} onTrouble={onTrouble} />}
    </section>
  );
}

function NameField({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <div className="field"><label htmlFor="sm-name">Name for this device</label>
      <input id="sm-name" value={value} maxLength={40} autoComplete="off" onChange={(e) => onChange(e.target.value)} />
      <span className="hint">Only you see it, to tell your devices apart. Agora stores it.</span></div>
  );
}
/** "Firefox on Mac": from the browser itself, and the member can change it. */
export function guessDeviceName(ua = typeof navigator === "undefined" ? "" : navigator.userAgent): string {
  const browser = /Edg\//.test(ua) ? "Edge" : /Firefox\//.test(ua) ? "Firefox" : /Chrome\//.test(ua) ? "Chrome" : /Safari\//.test(ua) ? "Safari" : "Browser";
  const os = /iPhone/.test(ua) ? "iPhone" : /iPad/.test(ua) ? "iPad" : /Android/.test(ua) ? "Android" : /Mac OS X/.test(ua) ? "Mac" : /Windows/.test(ua) ? "Windows" : /Linux/.test(ua) ? "Linux" : "";
  return os ? `${browser} on ${os}` : browser;
}

function NewKeys({ userId, config, onReady, onTrouble }: { userId: string; config: SecureConfig; onReady: Ready; onTrouble: (e: unknown) => void }) {
  const { busy, error, run, setError } = useAction();
  const [mode, setMode] = useState<Suite>(config.default_suite);
  const [pass, setPass] = useState<Passphrase>(EMPTY);
  const [name, setName] = useState(guessDeviceName);
  // The post-quantum suite is offered only when the server says it is switched on.
  const modes = config.suites.filter((s) => s === "openpgp" || config.pq_enabled);
  function create(e: FormEvent) {
    e.preventDefault();
    if (pass.problem) { setError(pass.problem); return; }
    void run(() => watched((async () => onReady(await (await crypto()).SecureDevice.create({ api: securemsg, userId, mode, passphrase: pass.value, name: name.trim() })))(), onTrouble));
  }
  return (
    <form className="stack" onSubmit={create} aria-label="Make new keys">
      <p className="small muted">Your keys are made in this browser. Only the public key is sent to Agora; the private key never leaves this device.
        Choose a passphrase you will remember: if you lose it, messages on this device cannot be recovered by anyone, including Agora.</p>
      {modes.length > 1 && (
        <div className="field"><label htmlFor="sm-mode">Encryption</label>
          <Select id="sm-mode" value={mode} onChange={(v) => setMode(v as Suite)} options={modes.map((m) => ({ value: String(m), label: MODE_LABELS[m] }))} />
          <span className="small muted">You can only message people whose devices use the same kind of encryption.</span>
        </div>
      )}
      <PassphraseFields onChange={setPass} />
      <NameField value={name} onChange={setName} />
      <Problem error={error} />
      <div><button className="btn btn-primary" disabled={busy}>{busy ? "Making keys…" : "Create keys on this device"}</button></div>
    </form>
  );
}

function Restore({ userId, onReady }: { userId: string; onReady: Ready }) {
  const { busy, error, run, setError } = useAction();
  const [file, setFile] = useState<File | null>(null);
  const [pass, setPass] = useState<Passphrase>(EMPTY);
  const [name, setName] = useState(guessDeviceName);
  function restore(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const locked = String(new FormData(e.currentTarget).get("backup_pass") ?? "");
    if (!file) { setError("Choose your backup file first."); return; }
    if (pass.problem) { setError(pass.problem); return; }
    void run(async () => {
      const { openBackup, MAX_BACKUP_BYTES } = await import("@/lib/securemsg/backup");
      if (file.size > MAX_BACKUP_BYTES) throw new Error("too large");
      const data = await openBackup(await file.text(), locked);
      const { device, newKey } = await (await crypto()).SecureDevice.restore({ api: securemsg, userId, data, passphrase: pass.value, name: name.trim() });
      const from = `from the backup of ${formatDay(data.made)}`;
      onReady(device, newKey ? `Your messages are back ${from}. The old key had been removed from your account, so this device has a new one.` : `Your messages, contacts and keys are back ${from}.`);
    });
  }
  return (
    <form className="stack" onSubmit={restore} aria-label="Restore a backup">
      <p className="small muted">This brings back your keys, contacts and messages, and this browser takes the place of the one the backup came from.
        Do not keep using both: new messages would reach only one of them.</p>
      <div className="field"><label htmlFor="sm-file">Backup file</label>
        <input id="sm-file" type="file" accept=".agorabackup,.json,application/json" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></div>
      <div className="field"><label htmlFor="sm-bpass">Backup passphrase</label><input id="sm-bpass" name="backup_pass" type="password" autoComplete="off" required /></div>
      <PassphraseFields label="New passphrase for this device" onChange={setPass} />
      <NameField value={name} onChange={setName} />
      <Problem error={error} />
      <div><button className="btn btn-primary" disabled={busy}>{busy ? "Restoring…" : "Restore"}</button></div>
    </form>
  );
}

function OwnKey({ userId, onReady, onTrouble }: { userId: string; onReady: Ready; onTrouble: (e: unknown) => void }) {
  const { busy, error, run, setError } = useAction();
  const [text, setText] = useState("");
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [pass, setPass] = useState<Passphrase>(EMPTY);
  const [name, setName] = useState(guessDeviceName);
  function check(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const current = String(new FormData(e.currentTarget).get("import_pass") ?? "");
    void run(async () => { setPreview(await (await import("@/lib/securemsg/pgp")).importKey(text, current)); setText(""); });
  }
  function create(e: FormEvent) {
    e.preventDefault();
    if (pass.problem) { setError(pass.problem); return; }
    void run(() => watched((async () => onReady(await (await crypto()).SecureDevice.create({ api: securemsg, userId, mode: "openpgp", passphrase: pass.value, name: name.trim(), ownKey: preview! })))(), onTrouble));
  }
  if (!preview) {
    return (
      <form className="stack" onSubmit={check} aria-label="Use my own PGP key">
        <p className="small muted">Your private key is read in this browser and never sent. Agora gets a copy of the public part without your name, e-mail or
          other people&rsquo;s signatures; you see it before anything is sent.</p>
        <p className="small"><Glyph k="caution" size="sm" className="sm-warn" /> The copy keeps the key&rsquo;s fingerprint. Anyone who already has your public key can recognise you by it. For the most privacy, use new keys instead.</p>
        <div className="field"><label htmlFor="sm-imp">Your private key (ASCII armour)</label>
          <textarea id="sm-imp" rows={5} required value={text} spellCheck={false} autoComplete="off" placeholder="-----BEGIN PGP PRIVATE KEY BLOCK-----" onChange={(e) => setText(e.target.value)} /></div>
        <div className="field"><label htmlFor="sm-imp-file">Or choose a key file</label>
          <input id="sm-imp-file" type="file" accept=".asc,.txt,.key,.gpg" onChange={(e) => { const f = e.target.files?.[0]; if (f && f.size < 1_000_000) void f.text().then(setText); }} /></div>
        <div className="field"><label htmlFor="sm-imp-pass">That key&rsquo;s current passphrase</label><input id="sm-imp-pass" name="import_pass" type="password" autoComplete="off" /></div>
        <Problem error={error} />
        <div><button className="btn btn-primary" disabled={busy}>{busy ? "Checking…" : "Check this key"}</button></div>
      </form>
    );
  }
  return (
    <form className="stack" onSubmit={create} aria-label="Publish the nameless copy">
      <h3>What Agora and the people you write to will get</h3>
      <dl className="kv">
        <div><dt>Name on it</dt><dd>Agora member</dd></div>
        <div><dt>Left out</dt><dd>{preview.removed.length ? preview.removed.join(", ") : "Nothing: it had no name on it"}</dd></div>
        <div><dt>Fingerprint</dt><dd><Fingerprint value={preview.fpr} /></dd></div>
        <div><dt>Ends</dt><dd>{preview.expires ? formatDay(preview.expires) : "Never"}</dd></div>
      </dl>
      <details><summary className="small">Show the exact public key</summary><pre className="sm-key-text">{preview.publicKey}</pre></details>
      <PassphraseFields onChange={setPass} />
      <NameField value={name} onChange={setName} />
      <Problem error={error} />
      <div className="row">
        <button className="btn btn-primary" disabled={busy}>{busy ? "Setting up…" : "Use this key"}</button>
        <button type="button" className="btn btn-ghost" onClick={() => setPreview(null)}>Cancel</button>
      </div>
    </form>
  );
}
