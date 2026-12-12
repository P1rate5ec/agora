"use client";
// Community admin tools on a question or post (shown only when the server says `can.moderate`), inside the post's
// "More" sheet and set apart from the member actions. Remove or restore it in this community, or ban its writer from
// posting here; both ask for confirmation. Admins never learn who wrote an anonymous post: only the post's id is sent,
// and the server finds the writer.
import { useState } from "react";
import { communityLabel, questions } from "@/lib/api/questions";
import { ConfirmButton } from "@/components/Confirm";
import { toast } from "@/components/kit";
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
      toast({ message: done, tone: "success" });
      setMode("none");
      setReason("");
      onDone();
    } catch (e) {
      setErr(errText(e, "That did not work. Try again."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="q-mod" aria-label={`Admin tools for ${label}`}>
      <h3 className="q-label">Admin · {label}</h3>
      <div className="q-mod-row">
        {removed ? (
          <button type="button" className="btn btn-sm" disabled={busy}
            onClick={() => act(() => questions.moderate(slug, kind, targetId, false, ""), "Restored.")}>Restore</button>
        ) : (
          <button type="button" className={`btn btn-sm${mode === "remove" ? " is-on" : ""}`} aria-expanded={mode === "remove"}
            onClick={() => setMode(mode === "remove" ? "none" : "remove")}>Remove</button>
        )}
        <button type="button" className={`btn btn-sm${mode === "ban" ? " is-on" : ""}`} aria-expanded={mode === "ban"}
          onClick={() => setMode(mode === "ban" ? "none" : "ban")}>Ban from {label}</button>
      </div>
      {mode !== "none" && (
        <div className="q-mod-form stack" role="group" aria-label={mode === "remove" ? "Remove" : "Ban writer"}>
          <label className="field small">{mode === "remove" ? "Reason (the writer sees it)" : "Reason (the writer is told they were banned)"}
            <input value={reason} maxLength={mode === "remove" ? 150 : 300} onChange={(e) => setReason(e.target.value)}
              placeholder={mode === "remove" ? "e.g. Off topic for this community" : "e.g. Repeated spam"} autoFocus />
          </label>
          <p className="small muted">{mode === "remove"
            ? "Hidden from everyone but its writer and this community's admins. You can restore it."
            : "They can still read the community but can't ask, answer or vote here. You won't see who they are if they posted anonymously."}</p>
          <div className="row">
            {mode === "remove" ? (
              <ConfirmButton label="Remove" question={`Remove this from ${label}?`} yesLabel="Yes, remove" disabled={busy}
                onConfirm={() => act(() => questions.moderate(slug, kind, targetId, true, reason.trim()), `Removed from ${label}.`)} />
            ) : (
              <ConfirmButton label="Ban" question={`Ban this writer from ${label}?`} yesLabel="Yes, ban" disabled={busy}
                onConfirm={() => act(() => questions.ban(slug, kind, targetId, reason.trim()), `The writer can no longer post in ${label}.`)} />
            )}
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setMode("none")}>Cancel</button>
          </div>
        </div>
      )}
      {msg && <p role="status" className="small muted">{msg}</p>}
      {err && <p role="alert" className="alert alert-error small">{err}</p>}
    </section>
  );
}
