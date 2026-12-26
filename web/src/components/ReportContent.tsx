"use client";
import { useId, useState } from "react";
import { Glyph } from "@/components/Glyph";
import { ActionItem, ActionList, BottomSheet } from "@/components/kit";
import { moderation, REPORT_REASONS, type ReportReason } from "@/lib/api/moderation";
import { REASON_LABELS } from "@/lib/api/safety";
import { useAction } from "@/lib/useAction";

const upper = (t: string) => t.charAt(0).toUpperCase() + t.slice(1);

export interface ReportPart { surface: string; id: string | null | undefined; what: string; mine?: boolean; /** An AI agent in a list may be one of two kinds; its member id says which. */ agent?: boolean }

/** Report anything a member wrote, in two taps: "Report", then what is wrong with it. One line in any screen:
 *
 *   <ReportContent surface="surveys:comment" id={c.id} what="this comment" mine={c.mine} />
 *   <ReportContent parts={[{ surface: "handover:project", id: p.id, what: "the project" }, ...]} />   (asks which one)
 *
 * `surface` is the "<module>:<key>" of the module's reportable.py; the server reads the text and its author itself.
 * Nothing is shown for the reader's own words (`mine`) or without an id. A test keeps every surface reachable
 * (lib/__tests__/reportable.test.ts). */
export function ReportContent(props: ReportPart | { parts: ReportPart[] }) {
  const parts = ("parts" in props ? props.parts : [props]).filter((p) => p.id && !p.mine);
  const [picked, setPicked] = useState<ReportPart | null>(null);
  const [open, setOpen] = useState(false);
  const [sent, setSent] = useState(false);
  const [details, setDetails] = useState("");
  const act = useAction();
  const field = useId();
  if (!parts.length) return null;
  const one = picked ?? (parts.length === 1 ? parts[0]! : null);
  const name = parts.length === 1 ? parts[0]!.what : "something here";
  async function send(reason: ReportReason) {
    if (act.busy || !one) return;
    if (await act.run(async () => { await moderation.report({ ...(one.agent ? { kind: "agent" as const, target_id: one.id! } : { kind: "content" as const, target_id: `${one.surface}:${one.id}` }), reason, details: details.trim() || undefined }); return true; })) {
      setOpen(false);
      setSent(true);
    }
  }
  return (
    <>
      <button type="button" className="btn btn-sm btn-ghost" aria-label={sent ? undefined : `Report ${name}`} disabled={sent} onClick={() => { setPicked(null); setOpen(true); }}>
        <Glyph k="report" /> {sent ? "Reported" : "Report"}
      </button>
      {sent && <span role="status" className="small muted">Thanks. Agora&apos;s moderators will look at it.</span>}
      <BottomSheet open={open} onClose={() => setOpen(false)} title={one ? `Report ${one.what}` : "What do you want to report?"}
        description={one ? "Tap what is wrong to send the report. The person who wrote it is not told who reported it." : undefined}>
        {!one ? (
          <ActionList>{parts.map((p) => <ActionItem key={`${p.surface}:${p.id}`} glyph="report" onClick={() => setPicked(p)}>{upper(p.what)}</ActionItem>)}</ActionList>
        ) : <div className="stack">
          {act.error && <p role="alert" className="alert alert-error small">{act.error}</p>}
          <div className="field">
            <label htmlFor={field}>Anything to add? (optional)</label>
            <textarea id={field} rows={2} maxLength={2000} value={details} onChange={(e) => setDetails(e.target.value)} />
          </div>
          <ActionList>
            {REPORT_REASONS.map((r) => <ActionItem key={r} glyph="report" disabled={act.busy} onClick={() => void send(r)}>{REASON_LABELS[r] ?? r}</ActionItem>)}
          </ActionList>
        </div>}
      </BottomSheet>
    </>
  );
}
