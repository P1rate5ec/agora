"use client";
// Community admin tools on a question or post (shown only when the server says `can.moderate`). Remove or restore it
// in this community, or ban its writer from posting here. Admins never learn who wrote an anonymous post: only the
// post's id is sent, and the server finds the writer.
import { useState, type FormEvent } from "react";
import { communityLabel, questions } from "@/lib/api/questions";
import { errText } from "./parts";

export function ModTools({ slug, kind, targetId, removed, onDone }: {
  slug: string; kind: "question" | "post"; targetId: string; removed: boolean; onDone: () => void;
}) {
  const [mode, setMode] = useState<"none" | "remove" | "ban">("none");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const label = communityLabel(slug);

  async function act(fn: () => Promise<unknown>, done: string) {
    setBusy(true);
    setErr(null);
    try {
      await fn();
      setMsg(done);
      setMode("none");
      setReason("");
      onDone();
    } catch (e) {
      setErr(errText(e, "That did not work. Try again."));
    } finally {
      setBusy(false);
    }
  }
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (mode === "remove") act(() => questions.moderate(slug, kind, targetId, true, reason.trim()), `Removed from ${label}.`);
    if (mode === "ban") act(() => questions.ban(slug, kind, targetId, reason.trim()), `The writer can no longer post in ${label}.`);
  };

  return (
    <span className="q-mod">
      {removed ? (
        <button type="button" className="btn btn-ghost btn-sm" disabled={busy}
          onClick={() => act(() => questions.moderate(slug, kind, targetId, false, ""), "Restored.")}>Restore</button>
      ) : (
        <button type="button" className="btn btn-ghost btn-sm" aria-expanded={mode === "remove"}
          onClick={() => setMode(mode === "remove" ? "none" : "remove")}>Remove</button>
      )}
      <button type="button" className="btn btn-ghost btn-sm" aria-expanded={mode === "ban"}
        onClick={() => setMode(mode === "ban" ? "none" : "ban")}>Ban from {label}</button>
      {mode !== "none" && (
        <form className="card stack q-mod-form" onSubmit={submit} aria-label={mode === "remove" ? "Remove" : "Ban writer"}>
          <label className="small">{mode === "remove" ? "Reason (the writer sees it)" : "Reason (the writer is told they were banned)"}
            <input value={reason} maxLength={mode === "remove" ? 150 : 300} onChange={(e) => setReason(e.target.value)}
              placeholder={mode === "remove" ? "e.g. Off topic for this community" : "e.g. Repeated spam"} autoFocus />
          </label>
          <p className="small muted">{mode === "remove"
            ? "Hidden from everyone but its writer and this community's admins. You can restore it."
            : "They can still read the community but can't ask, answer or vote here. You won't see who they are if they posted anonymously."}</p>
          <div className="row">
            <button type="submit" className="btn btn-sm btn-primary" disabled={busy}>{mode === "remove" ? "Remove" : "Ban"}</button>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setMode("none")}>Cancel</button>
          </div>
        </form>
      )}
      {msg && <span role="status" className="small muted">{msg}</span>}
      {err && <span role="alert" className="alert alert-error small">{err}</span>}
    </span>
  );
}
