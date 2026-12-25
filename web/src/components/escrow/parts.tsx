"use client";
// Small pieces of the deal screens: a titled section, an action button that reports its own error, copy, a payment QR
// picture, file fingerprints made in the browser, the confirm sheet in front of every step that moves money.
import { useId, useRef, useState, type ReactNode } from "react";
import { BottomSheet, toast } from "@/components/kit";
import { Glyph } from "@/components/Glyph";
import type { GlyphName } from "@/lib/glyphs";
import { sha256Hex } from "@/lib/browserCrypto";
import { qrMatrix, qrPath } from "@/lib/qr";
import type { Deal } from "@/lib/api/escrow";
import "@/styles/escrow.css";

/** Run a call, then show the fresh deal. Resolves to true when it worked; the error is shown by the page. */
export type Act = (fn: () => Promise<unknown>, done?: string) => Promise<boolean>;
export interface Part { deal: Deal; act: Act }

export function Section({ title, glyph, children, note, id }: { title: string; glyph?: GlyphName; children: ReactNode; note?: ReactNode; id?: string }) {
  const auto = useId();
  return (
    <section className="card stack esc-section" aria-labelledby={auto} id={id}>
      <h2 className="esc-h" id={auto}>{glyph && <Glyph k={glyph} />}<span>{title}</span></h2>
      {note && <p className="small muted flush">{note}</p>}
      {children}
    </section>
  );
}

export function Fact({ k, children }: { k: string; children: ReactNode }) {
  return <div className="esc-fact"><dt>{k}</dt><dd>{children}</dd></div>;
}

/** A button that is busy while its call runs, so a second tap cannot send it twice. */
export function Go({ children, onGo, primary, danger, ghost, disabled, name }: {
  children: ReactNode; onGo: () => Promise<unknown>; primary?: boolean; danger?: boolean; ghost?: boolean; disabled?: boolean; name?: string;
}) {
  const [busy, setBusy] = useState(false);
  return (
    <button type="button" className={`btn btn-sm${primary ? " btn-primary" : ""}${danger ? " btn-danger" : ""}${ghost ? " btn-ghost" : ""}`}
      disabled={busy || disabled} aria-label={name} aria-busy={busy || undefined}
      onClick={async () => { setBusy(true); try { await onGo(); } finally { setBusy(false); } }}>
      {busy ? "Working…" : children}
    </button>
  );
}

/** Opens a sheet that says exactly what will happen; only its button runs `onYes`. The sheet stays open on an error. */
export function Ask({ label, name, title, children, yes, onYes, danger, primary, ghost, disabled, ready = true, onOpen }: {
  label: ReactNode; name?: string; title: string; children: ReactNode; yes: string; onYes: () => Promise<boolean>;
  danger?: boolean; primary?: boolean; ghost?: boolean; disabled?: boolean; /** The form inside is complete. */ ready?: boolean; onOpen?: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  async function go() {
    if (busy || !ready) return;
    setBusy(true);
    try { if (await onYes()) setOpen(false); } finally { setBusy(false); }
  }
  return (
    <>
      <button type="button" className={`btn btn-sm${primary ? " btn-primary" : ""}${danger ? " btn-danger" : ""}${ghost ? " btn-ghost" : ""}`}
        aria-label={name} disabled={disabled} onClick={() => { onOpen?.(); setOpen(true); }}>{label}</button>
      <BottomSheet open={open} onClose={() => { if (!busy) setOpen(false); }} title={title} width={520}
        footer={<div className="row esc-sheet-foot">
          <button type="button" className="btn btn-ghost" onClick={() => setOpen(false)} disabled={busy}>Not now</button>
          <button type="button" className={`btn ${danger ? "btn-danger" : "btn-primary"}`} disabled={busy || !ready} aria-busy={busy || undefined} onClick={() => void go()}>{busy ? "Working…" : yes}</button>
        </div>}>
        <div className="stack esc-sheet">{children}</div>
      </BottomSheet>
    </>
  );
}

export function Copy({ text, what }: { text: string; what: string }) {
  return (
    <button type="button" className="btn btn-sm" onClick={async () => {
      try {
        await navigator.clipboard.writeText(text);
        toast({ message: `Copied ${what}`, tone: "success" });
      } catch {
        toast({ message: "Copying is blocked here. Select the text and copy it.", tone: "error" });
      }
    }}>Copy {what}</button>
  );
}

/** A QR picture of a payment request, drawn here: the address goes to no web service. Always dark on white. */
export function Qr({ text, label }: { text: string; label: string }) {
  let m: boolean[][];
  try { m = qrMatrix(text); } catch { return null; }
  const n = m.length + 8;
  return (
    <svg className="esc-qr" viewBox={`-4 -4 ${n} ${n}`} role="img" aria-label={label} shapeRendering="crispEdges">
      <rect x={-4} y={-4} width={n} height={n} fill="#fff" /><path d={qrPath(m)} fill="#000" />
    </svg>
  );
}

export interface Print { name: string; sha256: string }
/** Pick files: their SHA-256 fingerprints are computed here, the files themselves are not sent anywhere. */
export function FilePrints({ value, onChange, label = "Files", hint }: { value: Print[]; onChange: (p: Print[]) => void; label?: string; hint?: string }) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function add(files: FileList | null) {
    if (!files?.length) return;
    setBusy(true);
    setErr(null);
    try {
      const more: Print[] = [];
      for (const f of Array.from(files)) more.push({ name: f.name, sha256: await sha256Hex(f) });
      onChange([...value, ...more.filter((x) => !value.some((v) => v.sha256 === x.sha256))]);
    } catch {
      setErr("This file could not be read. Try a smaller one, or an archive.");
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  }
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <input ref={input} id={id} type="file" multiple disabled={busy} aria-describedby={`${id}-h`} onChange={(e) => void add(e.target.files)} />
      <span id={`${id}-h`} className="small muted">{hint ?? "The files stay on your device. Only their fingerprints are kept with the deal, so everyone can later prove which files were meant. Send the files themselves in your chat."}</span>
      {busy && <span role="status" className="small">Reading…</span>}
      {err && <span role="alert" className="small alert-error-text">{err}</span>}
      {value.length > 0 && (
        <ul className="plain esc-files" aria-label="Chosen files">
          {value.map((p) => (
            <li key={p.sha256}><span className="esc-file"><span>{p.name}</span><code className="small muted">{p.sha256.slice(0, 16)}…</code></span>
              <button type="button" className="btn btn-sm btn-ghost" aria-label={`Remove ${p.name}`} onClick={() => onChange(value.filter((x) => x !== p))}>Remove</button></li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Fingerprints on record, and a way to check a file someone sent against them. */
export function PrintList({ prints, label }: { prints: string[]; label: string }) {
  const id = useId();
  const [said, setSaid] = useState<{ ok: boolean; name: string } | null>(null);
  if (!prints.length) return null;
  return (
    <details className="esc-prints">
      <summary>{prints.length === 1 ? "1 file fingerprint" : `${prints.length} file fingerprints`}</summary>
      <ul className="plain" aria-label={label}>{prints.map((p) => <li key={p}><code className="esc-break small">{p}</code></li>)}</ul>
      <div className="field"><label htmlFor={id}>Check a file you received</label>
        <input id={id} type="file" onChange={async (e) => {
          const f = e.target.files?.[0];
          if (f) setSaid({ ok: prints.includes(await sha256Hex(f)), name: f.name });
        }} /></div>
      {said && <p role="status" className={`small flush${said.ok ? "" : " alert-error-text"}`}>{said.ok ? `${said.name} is one of these files.` : `${said.name} is not one of these files.`}</p>}
    </details>
  );
}

export function Text({ label, value, onChange, rows = 3, max = 2000, hint, required }: {
  label: string; value: string; onChange: (v: string) => void; rows?: number; max?: number; hint?: string; required?: boolean;
}) {
  const id = useId();
  return (
    <div className="field"><label htmlFor={id}>{label}</label>
      <textarea id={id} rows={rows} maxLength={max} value={value} required={required} aria-describedby={hint ? `${id}-h` : undefined} onChange={(e) => onChange(e.target.value)} />
      {hint && <span id={`${id}-h`} className="small muted">{hint}</span>}</div>
  );
}
