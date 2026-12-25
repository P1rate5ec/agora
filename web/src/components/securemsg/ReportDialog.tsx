"use client";
import { useEffect, useState, type FormEvent } from "react";
import { REPORT_REASONS, type ReportReason } from "@/lib/api/moderation";
import { REASON_LABELS } from "@/lib/api/safety";
import type { Loaded, SecureDevice } from "@/lib/securemsg/client";
import { BottomSheet } from "@/components/kit";
import { Select } from "@/components/kit/Select";
import { Problem, useAction } from "./bits";

const MAX_MESSAGES = 10;
const MAX_CHARS = 1500;

/** Staff cannot read secure messages, so the member picks exactly what to show them. Nothing is attached by default. */
export function ReportDialog({ device, thread, userId, onClose, onSent }: { device: SecureDevice; thread: string; userId: string; onClose: () => void; onSent: () => void }) {
  const [msgs, setMsgs] = useState<Loaded[]>([]);
  const [picked, setPicked] = useState<string[]>([]);
  const [reason, setReason] = useState<ReportReason>("spam");
  const [note, setNote] = useState("");
  const { busy, error, run } = useAction();
  useEffect(() => {
    let alive = true;
    void device.messages(thread, 100).then((r) => { if (alive) setMsgs(r.items.filter((m) => m.from_user === userId)); }).catch(() => undefined);
    return () => { alive = false; };
  }, [device, thread, userId]);
  const chosen = msgs.filter((m) => picked.includes(m.key));
  const chars = [...note].length + chosen.reduce((n, m) => n + [...m.body].length, 0);
  const over = chars > MAX_CHARS || chosen.length > MAX_MESSAGES;
  const name = device.name(userId);
  function submit(e: FormEvent) {
    e.preventDefault();
    if (over) return;
    void run(() => device.report(userId, reason, note.trim(), chosen)).then((ok) => { if (ok) onSent(); });
  }
  return (
    <BottomSheet open onClose={onClose} title={`Report ${name}`} width={560}>
      <form className="stack" onSubmit={submit} aria-label={`Report ${name}`}>
        <p className="small">Agora cannot read this conversation. Staff see only what you tick here, and they will read it. {name} is not told.</p>
        <div className="field"><label htmlFor="sm-reason">Reason</label>
          <Select id="sm-reason" value={reason} onChange={(v) => setReason(v as ReportReason)} options={REPORT_REASONS.map((r) => ({ value: r, label: REASON_LABELS[r] ?? r }))} /></div>
        <div className="field"><label htmlFor="sm-note">What happened (optional)</label><textarea id="sm-note" rows={3} value={note} maxLength={MAX_CHARS} onChange={(e) => setNote(e.target.value)} /></div>
        {msgs.length > 0 && (
          <fieldset className="stack">
            <legend>Messages to show staff</legend>
            {msgs.map((m) => (
              <label key={m.key} className="check"><input type="checkbox" checked={picked.includes(m.key)} onChange={(e) => setPicked((p) => (e.target.checked ? [...p, m.key] : p.filter((k) => k !== m.key)))} />
                <span className="small" style={{ overflowWrap: "anywhere" }}>{m.body.length > 200 ? `${m.body.slice(0, 200)}…` : m.body}</span></label>
            ))}
          </fieldset>
        )}
        {over && <p role="alert" className="alert alert-error">Too much for one report: at most {MAX_MESSAGES} messages and {MAX_CHARS} characters. Pick fewer.</p>}
        <Problem error={error} />
        <div className="row"><button className="btn btn-danger" disabled={busy || over}>{busy ? "Sending…" : "Send report"}</button><button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button></div>
      </form>
    </BottomSheet>
  );
}
