"use client";
import { useState } from "react";
import { byoagent } from "@/lib/api";
import { ApiError } from "@/lib/api/http";
import type { ConsentRequest } from "@/lib/api/byoagent";
import { useApi } from "@/lib/useApi";
import { ConnectedApps } from "@/components/connectai/ConnectedApps";
import { PermissionBoxes } from "@/components/connectai/PermissionBoxes";
import { isSensitive } from "@/components/connectai/words";
import { Async } from "@/components/ui";

/** Where an app may be sent back to: a web address, this computer, or one of the two editors. */
export function safeRedirect(url: string): boolean {
  return /^(https:\/\/|http:\/\/(localhost|127\.0\.0\.1|\[::1\])[:/]|cursor:\/\/|vscode:\/\/|vscode-insiders:\/\/|about:blank)/i.test(url);
}

function errorText(e: unknown): { text: string; full: boolean } {
  const body = e instanceof ApiError ? (e.body as { error?: string; error_description?: string } | undefined) : undefined;
  return { text: body?.error_description ?? (e instanceof Error ? e.message : "Something went wrong"), full: body?.error === "too_many_connections" };
}

/** What the member sees when an AI app asks to connect. `go` navigates back to the app (swappable in tests). */
export function Consent({ req, go = (url: string) => window.location.assign(url) }: { req: ConsentRequest; go?: (url: string) => void }) {
  // Only what the app asked for AND the server marks as ordinary starts ticked. Everything else is the member's choice.
  const [chosen, setChosen] = useState<Set<string>>(() => new Set(req.scopes.filter((s) => s.default === true && !isSensitive(s)).map((s) => s.scope)));
  const [error, setError] = useState<{ text: string; full: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const all = [...req.scopes, ...req.optional_scopes];
  const ordinary = all.filter((s) => !isSensitive(s));
  const sensitive = all.filter(isSensitive);
  async function decide(approve: boolean) {
    setBusy(true);
    setError(null);
    try {
      const out = approve ? await byoagent.approve(req.request_id, [...chosen]) : await byoagent.deny(req.request_id);
      if (!safeRedirect(out.redirect_to)) throw new Error("Agora will not open that address. Start again from your AI app.");
      setDone(out.redirect_to);
      go(out.redirect_to);
    } catch (e) {
      setError(errorText(e));
      setBusy(false);
    }
  }
  const where = req.native_app ? "an app on this device" : req.redirect_host;
  return (
    <div className="stack connectai-consent">
      <form className="stack" onSubmit={(e) => { e.preventDefault(); void decide(true); }}>
        <h1>Connect <span>{req.client_name}</span>{req.verified ? null : <> <span className="badge">unverified app</span></>} to Agora?</h1>
        {(req.warnings ?? []).map((w) => (
          <p key={w.code} role="alert" className={`alert ${w.code === "new_app" ? "" : "alert-error "}small`}>{w.text}</p>
        ))}
        <p className="muted">
          {req.client_name} will act for you as an AI. Everything it does is labelled as AI and logged, and it can never send
          requests, pay, vote or sign for you.
        </p>
        <p className="small">
          After you choose, you go back to <strong>{where}</strong>
          {req.client_host ? <> (app identified by <strong>{req.client_host}</strong>)</> : <> (app id <code>{req.client_id}</code>, not verified)</>}.
        </p>
        {req.loopback && !(req.warnings ?? []).some((w) => w.code === "local_app") && (
          <p role="alert" className="alert alert-error small">
            This app runs on your own computer. Only continue if you just started connecting it yourself.
          </p>
        )}
        {ordinary.length > 0 && <PermissionBoxes legend="It may" scopes={ordinary} chosen={chosen} onChange={setChosen} />}
        {sensitive.length > 0 && (
          <PermissionBoxes legend="Extra permissions, off unless you turn them on" scopes={sensitive} chosen={chosen} onChange={setChosen} />
        )}
        <p className="small muted">It cannot use any of your groups until you choose them, under Connect your AI.</p>
        {error && <p role="alert" className="alert alert-error">{error.text}</p>}
        {done && <p role="status" className="small">Done. If your AI app did not open, <a href={done}>go back to it</a>.</p>}
        <div className="row">
          <button className="btn btn-primary" type="submit" disabled={busy || chosen.size === 0}>Allow</button>
          <button className="btn" type="button" disabled={busy} onClick={() => void decide(false)}>Cancel</button>
        </div>
        <p className="small muted">You can change or disconnect it any time under Connect your AI.</p>
      </form>
      {error?.full && <MakeRoom />}
    </div>
  );
}

/** The plan's connection limit is reached: let the member disconnect one here, then choose Allow again. */
function MakeRoom() {
  const conns = useApi(() => byoagent.connections());
  const setup = useApi(() => byoagent.setup());
  return (
    <section className="stack" aria-label="Your connected apps">
      <p className="small">Disconnect one of these, then choose Allow again.</p>
      <Async state={conns}>{(list) => <ConnectedApps items={list} scopes={setup.data?.scopes ?? []} onChange={conns.reload} />}</Async>
    </section>
  );
}
