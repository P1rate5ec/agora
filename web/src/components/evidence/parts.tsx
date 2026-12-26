"use client";
import { useCallback, useId, useRef, useState, type ReactNode } from "react";
import { Glyph } from "@/components/Glyph";
import { StateTag, toneOf } from "@/components/kit/Now";
import { toast } from "@/components/kit/Toast";
import { formatAbsolute } from "@/lib/format";
import { fingerprintFile, sizeLabel } from "@/lib/evidence/fingerprint";
import type { GlyphName } from "@/lib/glyphs";
import s from "./evidence.module.css";

/** Runs one action at a time; keeps its error next to the button that caused it. Resolves to true when it worked. */
export function useAct() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = useCallback(async (fn: () => Promise<unknown>, done?: string): Promise<boolean> => {
    setBusy(true);
    setError(null);
    try {
      await fn();
      if (done) toast({ message: done, tone: "success" });
      return true;
    } catch (e) {
      setError(e instanceof Error && e.message ? sentence(e.message) : "That did not work. Please try again.");
      return false;
    } finally { setBusy(false); }
  }, []);
  return { busy, error, setError, run };
}
const sentence = (m: string) => m.charAt(0).toUpperCase() + m.slice(1) + (/[.!?]$/.test(m) ? "" : ".");

export function ErrorLine({ text }: { text: string | null }) {
  return text ? <p role="alert" className="alert alert-error">{text}</p> : null;
}

export function Field({ id, label, hint, children }: { id: string; label: ReactNode; hint?: ReactNode; children: ReactNode }) {
  return <div className="field"><label htmlFor={id}>{label}</label>{children}{hint && <span className="hint" id={`${id}-hint`}>{hint}</span>}</div>;
}

export function State({ tone, k, children }: { tone: "ok" | "warn" | "bad" | "quiet"; k: GlyphName; children: ReactNode }) {
  // A word or two is a chip like everywhere else; a whole sentence stays a coloured line.
  if (typeof children === "string" && children.length <= 34) {
    const t = toneOf("", children);
    return <StateTag tone={t === "turn" ? t : tone === "ok" ? "good" : tone === "bad" ? "bad" : tone === "warn" ? "warn" : "quiet"}><Glyph k={k} size="sm" />{children}</StateTag>;
  }
  return <span className={`${s.state} ${s[tone]}`}><Glyph k={k} size="sm" />{children}</span>;
}

/** "What happens next", in one sentence. */
export function Next({ children }: { children: ReactNode }) {
  return <p className="now-box">{children}</p>;
}

/** Large radio choices with a line of explanation each. */
export function Choices<T extends string>({ legend, name, value, onChange, options }: {
  legend: string; name: string; value: T; onChange: (v: T) => void; options: { value: T; label: string; hint?: string; disabled?: boolean }[];
}) {
  return (
    <fieldset className={s.group}>
      <legend className={s.legend} style={{ marginBottom: 8 }}>{legend}</legend>
      {options.map((o) => (
        <label key={o.value} className={s.choice}>
          <input type="radio" name={name} value={o.value} checked={value === o.value} disabled={o.disabled} onChange={() => onChange(o.value)} />
          <strong>{o.label}</strong>{o.hint && <small>{o.hint}</small>}
        </label>
      ))}
    </fieldset>
  );
}

export interface HashedFile { name: string; size: number; sha256: string; file: File }

/** Picks a file and works out its fingerprint in this browser. The file itself goes nowhere. */
export function FilePick({ label, hint, value, onChange }: { label: string; hint?: string; value: HashedFile | null; onChange: (f: HashedFile | null) => void }) {
  const id = useId();
  const [state, setState] = useState<{ busy: boolean; share: number; error: string | null }>({ busy: false, share: 0, error: null });
  const [over, setOver] = useState(false);
  const run = useRef(0);
  const take = async (f: File | undefined) => {
    if (!f) return;
    const mine = ++run.current;
    onChange(null);
    setState({ busy: true, share: 0, error: null });
    try {
      const sha256 = await fingerprintFile(f, (share) => { if (mine === run.current) setState({ busy: true, share, error: null }); });
      if (mine !== run.current) return;
      setState({ busy: false, share: 1, error: null });
      onChange({ name: f.name, size: f.size, sha256, file: f });
    } catch {
      if (mine === run.current) setState({ busy: false, share: 0, error: "This file could not be read. Choose it again." });
    }
  };
  return (
    <div className={s.file} data-over={over} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); void take(e.dataTransfer.files[0]); }}>
      <span className={s.legend} id={`${id}-l`}>{label}</span>
      <input id={id} type="file" className="sr-only" aria-labelledby={`${id}-l`} aria-describedby={`${id}-h`} onChange={(e) => { void take(e.target.files?.[0]); e.target.value = ""; }} />
      <label htmlFor={id} className="btn btn-sm">{value ? "Choose another file" : "Choose a file"}</label>
      <div role="status" className="small">
        {state.busy ? `Reading the file on this device${state.share > 0 ? `, ${Math.round(state.share * 100)}%` : "…"}`
          : value ? <><span className={s.fileName}>{value.name}</span> <span className="muted">({sizeLabel(value.size)})</span> <State tone="ok" k="done">fingerprint ready</State></> : null}
      </div>
      {state.error && <p role="alert" className="alert-error-text small flush">{state.error}</p>}
      <span id={`${id}-h`} className="small muted">{hint ?? "Your browser works out a fingerprint of the file. The file stays on this device; only the fingerprint is sent."}</span>
    </div>
  );
}

/** Fingerprints and other details most people never need, folded away. */
export function Technical({ rows }: { rows: [string, string | null | undefined][] }) {
  const shown = rows.filter((r): r is [string, string] => !!r[1]);
  if (!shown.length) return null;
  return (
    <details className={s.tech}>
      <summary>Technical details</summary>
      {shown.map(([k, v]) => <div key={k} className="small"><span className="muted">{k}</span><code>{v}</code></div>)}
    </details>
  );
}

export function SealedAt({ at }: { at: string }) {
  return <time dateTime={at}>{formatAbsolute(at)}</time>;
}

export { fromBase64, toBase64 } from "@/lib/evidence/base64";
export function fileName(title: string, suffix: string): string {
  return `${title.trim().replace(/[^\p{L}\p{N}]+/gu, "-").replace(/^-|-$/g, "").slice(0, 60) || "agora"}${suffix}`;
}
