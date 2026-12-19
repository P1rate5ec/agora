"use client";
// Manage group > Join requests: interviews with people who want to join. An admin opens a private interview chat
// (with a video call link) for a newcomer, members say whether it felt like a good fit, and an admin then admits or
// declines. Ratings are shown as counts only. Matches services/agora/modules/requests/group_interviews.py.
import { useState } from "react";
import { requests, type Interview } from "@/lib/api/requests";
import { ApiError } from "@/lib/api/http";
import { useApi, type ApiState } from "@/lib/useApi";
import { channelUrl } from "@/lib/chatLinks";
import { callTarget } from "@/app/(app)/requests/InterviewBox";
import { toast } from "@/components/kit";

/** The API's short reasons, said plainly. */
export function interviewError(e: unknown, fallback: string): string {
  const m = e instanceof ApiError ? e.message : "";
  if (/already a member/i.test(m)) return "This person is already in the group.";
  if (/cannot interview this user/i.test(m)) return "An interview with this person can't be opened.";
  if (/has not accepted the interview invitation/i.test(m)) return "They haven't accepted the interview invitation yet, so they can't be admitted.";
  if (/already decided/i.test(m)) return "This interview was already decided.";
  if (/already open/i.test(m)) return "An interview with this person is already open.";
  return fallback;
}

/** Open (undecided) interviews for one group (null = do not load). */
export function useGroupInterviews(groupId: string | null) {
  return useApi(async () => (groupId ? (await requests.interviews()).filter((iv) => iv.kind === "group" && iv.group_id === groupId && iv.status !== "closed") : []), [groupId]);
}

export function GroupInterviews({ state, names, onAdmitted }: {
  state: ApiState<Interview[]>; names: Record<string, string>; onAdmitted: () => void;
}) {
  const list = state.data ?? [];
  if (state.error) {
    return <p role="alert" className="small alert-error">Could not load interviews. <button type="button" className="btn btn-sm" onClick={state.reload}>Try again</button></p>;
  }
  if (list.length === 0) return null;
  return (
    <section aria-labelledby="gint-h" className="stack">
      <h3 id="gint-h" className="st-sub">Interviews in progress</h3>
      <ul className="mlist" aria-label="Interviews in progress">
        {list.map((iv) => (
          <InterviewRow key={iv.id} iv={iv} name={(iv.newcomer_id && names[iv.newcomer_id]) || "The newcomer"}
            onDone={(admitted) => { state.setData((cur) => (cur ?? []).filter((x) => x.id !== iv.id)); if (admitted) onAdmitted(); }} />
        ))}
      </ul>
    </section>
  );
}

function InterviewRow({ iv, name, onDone }: { iv: Interview; name: string; onDone: (admitted: boolean) => void }) {
  const ratings = useApi(() => requests.groupInterviewRatings(iv.id), [iv.id]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function decide(admit: boolean) {
    setBusy(true);
    setErr(null);
    try {
      await requests.decideGroupInterview(iv.id, admit);
      toast({ message: admit ? `${name} was admitted to the group.` : `${name} was told the group decided not to admit them.`, tone: "success" });
      onDone(admit);
    } catch (e) {
      setErr(interviewError(e, "Could not save the decision. Try again."));
      setBusy(false);
    }
  }
  const r = ratings.data;
  return (
    <li className="greq">
      <div className="greq-main">
        <strong>{name}</strong>
        <p className="small muted flush">
          {ratings.error ? "Fit ratings could not be loaded." : !r ? "Loading fit ratings…"
            : r.yes + r.no === 0 ? "No fit ratings from members yet." : `Members' ratings so far: ${r.yes} good fit, ${r.no} not a fit.`}
        </p>
        <p className="small flush row">
          {iv.conversation_id && <a href={channelUrl(iv.conversation_id)} target="_blank" rel="noreferrer">Open the interview chat</a>}
          {iv.jitsi_url && <a href={iv.jitsi_url} {...callTarget(iv.jitsi_url)}>Join the video call</a>}
        </p>
        {err && <p role="alert" className="small alert-error flush">{err}</p>}
      </div>
      <div className="greq-acts">
        <button type="button" className="btn btn-sm btn-primary" disabled={busy} aria-label={`Admit ${name}`} onClick={() => void decide(true)}>Admit</button>
        <button type="button" className="btn btn-sm" disabled={busy} aria-label={`Do not admit ${name}`} onClick={() => void decide(false)}>Don&apos;t admit</button>
      </div>
    </li>
  );
}
