"use client";
import { useState } from "react";
import { overmyshoulder } from "@/lib/api/overmyshoulder";

export const message = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong");

/** Open a blank tab now (inside the click, so it is not blocked as a pop-up), then send it to the call. The signed
 * link is never rendered or stored; without a new tab the call opens in this one. */
export async function openCall(before: () => Promise<unknown>, id: string): Promise<void> {
  const tab = window.open("about:blank", "_blank");
  if (tab) tab.opener = null;
  try {
    await before();
    const { url } = await overmyshoulder.session(id);
    if (tab) tab.location.replace(url);
    else window.location.assign(url);
  } catch (e) {
    tab?.close();
    throw e;
  }
}

/** The on-camera rules, shown until the member agrees, then a plain join button. */
export function CameraGate({ notices, agreed, label, agreeLabel, onGo }: {
  notices: Record<string, string>;
  agreed: boolean;
  label: string;
  agreeLabel: string;
  onGo: () => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function go() {
    setBusy(true);
    setErr(null);
    try {
      await onGo();
      setOpen(false);
    } catch (e) {
      setErr(message(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="stack" style={{ alignItems: "flex-start" }}>
      {!open && (
        <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={agreed ? go : () => setOpen(true)}>
          {label}
        </button>
      )}
      {open && (
        <div className="notice stack" role="group" aria-label="Before you go on camera">
          <p><strong>Before you go on camera</strong></p>
          <p>{notices.privacy}</p>
          <p>{notices.unpublished}</p>
          <p>{notices.recording}</p>
          <div className="row">
            <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={go}>{agreeLabel}</button>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setOpen(false)}>Not now</button>
          </div>
        </div>
      )}
      {err && <p role="alert" className="alert alert-error">{err}</p>}
    </div>
  );
}
