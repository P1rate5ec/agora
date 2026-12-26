"use client";
// Name, address, commands and listing of a third-party bot. Editing starts from what is saved and sends only changes.
import { useState } from "react";
import type { BotIn, OwnedBot } from "@/lib/api/bots";
import { slash } from "./BotInfo";

const commandList = (s: string) => s.split(/[\s,]+/).filter(Boolean).map(slash);

export function BotForm({ bot, submitLabel, busy, onSubmit }: {
  bot?: OwnedBot; submitLabel: string; busy: boolean; onSubmit: (values: BotIn) => void;
}) {
  const [v, setV] = useState({
    name: bot?.name ?? "", url: bot?.webhook_url ?? "", description: bot?.description ?? "", commands: (bot?.commands ?? []).map(slash).join(" "), isPublic: bot?.is_public ?? false,
  });
  return (
    <form className="stack" onSubmit={(e) => {
      e.preventDefault();
      onSubmit({ name: v.name.trim(), webhook_url: v.url.trim(), description: v.description.trim(), commands: commandList(v.commands), is_public: v.isPublic });
    }}>
      {!bot && (
        <div className="field"><label htmlFor="bf-name">Bot name</label><input id="bf-name" value={v.name} required minLength={2} maxLength={100} onChange={(e) => setV({ ...v, name: e.target.value })} /></div>
      )}
      <div className="field">
        <label htmlFor="bf-url">Webhook address</label>
        <input id="bf-url" type="url" inputMode="url" value={v.url} required maxLength={500} placeholder="https://" onChange={(e) => setV({ ...v, url: e.target.value })} />
        <span className="hint">Your server, reachable over https. Agora sends it the messages addressed to your bot.</span>
      </div>
      <div className="field"><label htmlFor="bf-desc">Description</label><textarea id="bf-desc" rows={2} value={v.description} maxLength={500} onChange={(e) => setV({ ...v, description: e.target.value })} /></div>
      <div className="field">
        <label htmlFor="bf-cmds">Commands (optional)</label>
        <input id="bf-cmds" value={v.commands} placeholder="/quiz /score" onChange={(e) => setV({ ...v, commands: e.target.value })} />
        <span className="hint">Up to 10, separated by spaces.</span>
      </div>
      <label className="check"><input type="checkbox" checked={v.isPublic} onChange={(e) => setV({ ...v, isPublic: e.target.checked })} /> List it in the directory so others can add it</label>
      <div className="row"><button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Working…" : submitLabel}</button></div>
    </form>
  );
}

/** The signing secret, shown once, with a copy button. */
export function SecretOnce({ secret, note }: { secret: string; note?: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="stack alert alert-warning" role="group" aria-label="Your new secret">
      <p className="flush"><strong>Copy the signing secret now.</strong> Agora shows it only this once. {note}</p>
      <div className="field">
        <label htmlFor="bot-secret">Secret to copy</label>
        <input id="bot-secret" readOnly value={secret} onFocus={(e) => e.currentTarget.select()} style={{ fontFamily: "var(--font-mono, monospace)" }} />
      </div>
      <div className="row">
        <button type="button" className="btn btn-sm" onClick={async () => {
          try { await navigator.clipboard.writeText(secret); setCopied(true); } catch { /* the field can be selected instead */ }
        }}>{copied ? "Copied" : "Copy"}</button>
      </div>
    </div>
  );
}
