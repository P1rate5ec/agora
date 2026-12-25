"use client";
import { useEffect, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import type { SecureDevice } from "@/lib/securemsg/client";
import { SecureError } from "@/lib/securemsg/base";
import { plainError } from "@/lib/securemsg/errors";
import { startFreshSignIn } from "@/lib/auth/stepUp";
import { groupFingerprint } from "@/lib/securemsg/safety";

/** Re-render whenever the unlocked device changes (here, in another tab, or after a sync). */
export function useDevice(device: SecureDevice): number {
  return useSyncExternalStore(device.subscribe, () => device.version, () => 0);
}

/** An error box that also offers the way out when Agora wants a fresh sign-in first. */
export function Problem({ error }: { error: unknown }) {
  if (!error) return null;
  const reauth = error instanceof SecureError && error.code === "reauth";
  return (
    <div role="alert" className="alert alert-error stack">
      <span>{typeof error === "string" ? error : plainError(error)}</span>
      {reauth && <span><button type="button" className="btn btn-sm" onClick={() => void startFreshSignIn()}>Sign in again</button></span>}
    </div>
  );
}

/** One action at a time, with its error. */
export function useAction(): { busy: boolean; error: unknown; run: (fn: () => Promise<unknown>) => Promise<boolean>; setError: (e: unknown) => void } {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  async function run(fn: () => Promise<unknown>): Promise<boolean> {
    setBusy(true);
    setError(null);
    try {
      await fn();
      return true;
    } catch (e) {
      if (alive.current) setError(e);
      return false;
    } finally {
      if (alive.current) setBusy(false);
    }
  }
  return { busy, error, run, setError };
}

export function Fingerprint({ value, label = "Fingerprint" }: { value: string; label?: string }) {
  return <code className="sm-fpr" aria-label={label}>{groupFingerprint(value)}</code>;
}

export function PaneHead({ title, sub, onBack, actions, level: H = "h2" }: { title: ReactNode; sub?: ReactNode; onBack?: () => void; actions?: ReactNode; level?: "h2" | "h3" }) {
  return (
    <div className="sm-head">
      {onBack && <button type="button" className="btn btn-sm btn-ghost sm-back" onClick={onBack} aria-label="Back to conversations">‹ Back</button>}
      <div className="sm-head-main"><H>{title}</H>{sub && <div className="sm-head-sub">{sub}</div>}</div>
      {actions}
    </div>
  );
}

export function saveFile(name: string, text: string, type = "application/octet-stream"): void {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
export const list = (names: string[]): string => (names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`);
