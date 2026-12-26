"use client";
// Staff: one report with everything needed to decide it. Every action opens a sheet that says what will happen first.
import { useState } from "react";
import { moderation } from "@/lib/api";
import { ApiError } from "@/lib/api/http";
import type { Report, ReportedContent, ResolveAction } from "@/lib/api/moderation";
import { REASON_LABELS } from "@/lib/api/safety";
import { staffSafety } from "@/lib/api/staffSafety";
import { needsStaffStepUp } from "@/lib/auth/stepUp";
import { StaffStepUp } from "@/components/StaffStepUp";
import { ConfirmButton } from "@/components/Confirm";
import { timeAgo } from "@/components/ui";
import { ReportedText } from "./ReportedText";
import { Id, StaffAction, staffErrorText, useStaffList } from "./staffKit";

/** Kinds whose author the server cannot read from the report itself (third-pass N11): a moderator names them. */
const UNBOUND_KINDS = new Set(["chat_message", "other"]);
const KIND_LABEL: Record<string, string> = { chat_message: "Chat message", feed_status: "Post", user: "Member", profile: "Profile", group: "Group",
  agent: "AI agent", question: "Question", question_post: "Answer or reply" };
const REMOVABLE = (r: Report) => r.kind !== "user" && !(r.kind === "other" && r.label === "Something else");
const NOTE = { name: "note", label: "Note to the member", hint: "They read this. Do not say who reported it.", multiline: true, maxLength: 2000 };
const times = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

function pastWords(h: NonNullable<Report["history"]>): string {
  const done = [h.warned && times(h.warned, "warning", "warnings"), h.removed && times(h.removed, "removal", "removals"), h.suspended && times(h.suspended, "suspension", "suspensions")].filter(Boolean);
  const earlier = Math.max(0, h.reports - 1);
  if (!done.length && !earlier) return "First report about this member in 180 days.";
  return `In the last 180 days: ${[earlier && times(earlier, "other report", "other reports"), ...done].filter(Boolean).join(", ")}.`;
}

export function ReportCard({ report: r, onDone, onAssigned }: { report: Report; onDone: (updated: Report | null) => void; onAssigned?: (updated: Report) => void }) {
  const needsAuthor = UNBOUND_KINDS.has(r.kind) && !r.target_user_id && !r.has_author;
  const [author, setAuthor] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [stepUp, setStepUp] = useState(false);
  const [noCopy, setNoCopy] = useState(false); // the evidence copy failed: offer removing without one
  const second = r.status === "awaiting_second";
  const who = r.author_hidden ? "The author (written without a name)" : r.author_name ?? "The member";

  async function resolve(action: ResolveAction, note = "", withoutCopy = false): Promise<string> {
    setError(null);
    const target = action !== "dismiss" && needsAuthor ? author.trim() : "";
    if (action !== "dismiss" && needsAuthor && !target) throw new ApiError(400, "Name the author first: paste the member id of the person who wrote the reported message.");
    try {
      const out = await (withoutCopy ? moderation.resolve(r.id, action, note, target || undefined, true) : moderation.resolve(r.id, action, note, target || undefined));
      onDone(out);
      return out.status === "awaiting_second" ? "Proposed. Another staff member has to confirm it." : action === "dismiss" ? "Dismissed." : "Done. The member was told.";
    } catch (e) {
      if (action === "remove_content" && e instanceof ApiError && e.status === 409 && /could not be copied/.test(e.message)) {
        setNoCopy(true);
        return "Nothing was removed yet: no evidence copy could be made. Choose on the report.";
      }
      throw e;
    }
  }
  async function quietly(fn: () => Promise<unknown>, failed: string) {
    setError(null);
    try {
      await fn();
    } catch (e) {
      if (needsStaffStepUp(e)) setStepUp(true);
      else setError(staffErrorText(e, failed));
    }
  }
  const dismiss = () => quietly(() => resolve("dismiss"), "Could not dismiss this report. Try again.");
  const name = r.label ?? KIND_LABEL[r.kind] ?? "Something else";
  const reason = REASON_LABELS[r.reason] ?? "Other";

  return (
    <article className="card stack" aria-label={`Report: ${name}, ${reason}`}>
      <div className="spread">
        <div className="row"><strong>{name}</strong><span className="tag">{reason}</span>
          {r.urgent && <span className="tag tag-accent">Urgent</span>}{r.overdue && <span className="tag tag-accent">Overdue</span>}{r.source === "auto" && <span className="tag">Found by the filter</span>}</div>
        <span className="small muted">{timeAgo(r.created_at)}</span>
      </div>
      {(r.target_user_id || r.has_author) && (
        <p className="small flush">About: <strong>{who}</strong>{r.target_user_id && <> <Id>{r.target_user_id}</Id></>}{r.history && <span className="muted"> · {pastWords(r.history)}</span>}</p>
      )}
      {r.details && <p className="flush"><span className="small muted">The reporter wrote: </span>{r.details}</p>}
      {!!r.same && <p className="small muted flush">{times(r.same, "other open report is", "other open reports are")} about the same thing. Dismissing or removing settles them all.</p>}
      {r.kind === "question" || r.kind === "question_post" ? <ReportedText reportKind={r.kind} targetId={r.target_id} /> : r.source !== "staff" && <Reported id={r.id} key={`${r.kind}:${r.target_id}`} onPoint={second ? undefined : (t) => quietly(async () => onAssigned?.(await moderation.pointAtPart(r.id, t)), "Could not point the report at this part. Try again.")} />}
      {second && (
        <p className="small flush" role="status">
          {r.proposed_action === "ban" ? "Ban" : "Suspension"} proposed{r.proposed_by ? <> by <Id>{r.proposed_by}</Id></> : ""}: another moderator (or an admin) must confirm it.
        </p>
      )}
      {needsAuthor && (
        <label className="stack small">
          <span>Author of the reported {r.kind === "chat_message" ? "message" : "content"} (member id). Needed for every
            action except dismiss: check the message in chat first.</span>
          <input className="input" value={author} onChange={(e) => setAuthor(e.target.value)} placeholder="member id" aria-label="Author of the reported content" />
          {r.claimed_user_id && <span className="muted">The reporter named {r.claimed_user_id} (not verified; never acted on by itself).</span>}
        </label>
      )}
      {stepUp && <StaffStepUp />}
      {error && <p role="alert" className="alert alert-error flush">{error}</p>}
      {r.assigned_to && <p className="small muted flush">Taken by <Id>{r.assigned_to}</Id></p>}
      {noCopy && (
        <div className="row"><span className="small">No evidence copy could be made, so nothing was removed.</span><ConfirmButton label="Remove without a copy" yesLabel="Remove" question="Remove it now and keep no evidence of the content?"
          onConfirm={() => quietly(() => resolve("remove_content", "", true), "Could not remove it. Try again.")} /></div>
      )}
      <div className="row">
        {!r.assigned_to && <button type="button" className="btn btn-sm btn-ghost" onClick={() => void quietly(async () => onAssigned?.(await moderation.assign(r.id)), "Could not take this report. Try again.")}>Take it</button>}
        {r.urgent ? <ConfirmButton label="Dismiss" yesLabel="Dismiss it" danger={false} question="This report is urgent. Dismiss it: no rule was broken?" onConfirm={dismiss} />
          : <button type="button" className="btn btn-sm" onClick={() => void dismiss()}>Dismiss</button>}
        <StaffAction label="Warn" title="Send a warning?" confirm="Send the warning" fields={[NOTE]} run={(v) => resolve("warn", v.note)}
          effect={<p>{who} gets a notice with the reason and your note. Nothing is removed. They can appeal once.</p>} />
        {REMOVABLE(r) && <StaffAction label="Remove content" title="Remove it?" confirm="Remove it" danger fields={[NOTE]} run={(v) => resolve("remove_content", v.note)}
          effect={<p>{r.kind === "chat_message" || r.kind === "feed_status" ? "It is deleted for everyone and cannot be put back." : "Nobody can read it any more. If an appeal is granted within 30 days, it is put back."} {who} is told why and can appeal once.</p>} />}
        <StaffAction label={second && r.proposed_action === "suspend" ? "Confirm suspension" : "Suspend"} title={second && r.proposed_action === "suspend" ? "Confirm the suspension?" : "Propose a suspension?"}
          confirm={second && r.proposed_action === "suspend" ? "Suspend the account" : "Propose it"} danger fields={[NOTE]} run={(v) => resolve("suspend", v.note)}
          effect={second && r.proposed_action === "suspend"
            ? <p>{who} is signed out everywhere and can&apos;t use Agora, chat or the feed until staff lift it. They can appeal once.</p>
            : <p>Nothing happens yet. A different staff member has to confirm it; then {who} can&apos;t use Agora until staff lift it.</p>} />
        <StaffAction label={second && r.proposed_action === "ban" ? "Confirm ban" : "Ban"} title={second && r.proposed_action === "ban" ? "Confirm the ban?" : "Propose a ban?"}
          confirm={second && r.proposed_action === "ban" ? "Ban the account" : "Propose it"} danger fields={[NOTE]} run={(v) => resolve("ban", v.note)}
          effect={second && r.proposed_action === "ban"
            ? <p>{who} is closed out of Agora, chat and the feed for good. They can appeal once.</p>
            : <p>Nothing happens yet. A different staff member has to confirm it; then {who} is closed out of Agora, chat and the feed.</p>} />
        {r.source !== "staff" && (
          <StaffAction label="Keep a copy" title="Keep a copy as evidence?" confirm="Keep it" reason maxReason={500}
            effect={<p>For something serious the reporter did not mark that way. An encrypted copy is kept for a limited time, even if the content or the account is deleted. Only an admin can open it.</p>}
            run={async (v) => { await staffSafety.keepCopy(r.id, v.reason!); return "A copy is kept."; }} />
        )}
      </div>
    </article>
  );
}

const STATE: Partial<Record<ReportedContent["state"], string>> = {
  gone: "It no longer exists: the author or somebody else deleted it.", unreachable: "The chat or feed does not answer right now. Try again in a minute.",
  elsewhere: "It cannot be opened from here. Look at it in the feature it belongs to.",
};

type Point = (targetId: string) => Promise<void>;
function Reported({ id, onPoint }: { id: string; onPoint?: Point }) {
  const [open, setOpen] = useState(false);
  return open ? <Words id={id} onPoint={onPoint} onHide={() => setOpen(false)} />
    : <div className="row"><button type="button" className="btn btn-sm" onClick={() => setOpen(true)}>Read what was reported</button><span className="small muted">Reading is logged.</span></div>;
}

const Quote = ({ text }: { text: ReportedContent["text"] }) => <>{text.map((t, i) => <div key={i}><p className="small muted flush">{t.name.charAt(0).toUpperCase() + t.name.slice(1)}</p><blockquote className="staff-row-text">{t.text}</blockquote></div>)}</>;

function Words({ id, onHide, onPoint }: { id: string; onHide: () => void; onPoint?: Point }) {
  const q = useStaffList(() => moderation.reported(id), [id]);
  if (q.off) return <p className="small muted flush" role="status">This report was already handled.</p>;
  if (q.error || q.refusal) return <p role="alert" className="small flush">{q.refusal ? "Your staff role does not cover this." : "Could not open it."} <button type="button" className="btn btn-sm btn-ghost" onClick={q.reload}>Try again</button></p>;
  if (!q.data) return <p className="small muted flush" role="status">Opening it…</p>;
  const c = q.data;
  return (
    <div className="stack" role="group" aria-label="What was reported">
      {STATE[c.state] && <p className="small muted flush" role="status">{STATE[c.state]}</p>}
      {c.state === "removed" && <p className="small muted flush" role="status">Already removed. This is what is left.</p>}
      <Quote text={c.text} />
      {!!c.pictures && <p className="small muted flush">{times(c.pictures, "picture is", "pictures are")} attached. Open it in the app to see {c.pictures === 1 ? "it" : "them"}.</p>}
      {!!c.parts?.length && (
        <details>
          <summary>{times(c.parts.length, "part", "parts")} written inside it</summary>
          <p className="small muted">If the report is about one of them, choose it. Your decision then reaches the person who wrote it.</p>
          <ul className="plain stack">
            {c.parts.map((p) => (
              <li key={p.target_id} className="stack" aria-label={p.label}>
                <p className="small flush"><strong>{p.label}</strong> · {p.author_hidden ? "written without a name" : p.author_name ?? "author not known"}{p.removed && " · already removed"}</p>
                <Quote text={p.text} />
                {onPoint && !p.removed && <div><ConfirmButton label="It is about this" yesLabel="Yes, this part" danger={false} question="Make the report about this part?" onConfirm={() => onPoint(p.target_id)} /></div>}
              </li>
            ))}
          </ul>
        </details>
      )}
      <div><button type="button" className="btn btn-sm btn-ghost" onClick={onHide}>Hide it</button></div>
    </div>
  );
}
