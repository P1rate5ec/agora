"use client";
// Manage group > Join requests: interviews with people who want to join. An admin opens a private interview chat
// (with a video call link) for a newcomer, members say whether it felt like a good fit, and an admin then admits or
// declines. Ratings are shown as counts only. Matches services/agora/modules/requests/group_interviews.py.
import { useEffect, useRef, useState } from "react";
import { requests, type Interview } from "@/lib/api/requests";
import { ApiError } from "@/lib/api/http";
import { useApi, type ApiState } from "@/lib/useApi";
import { channelUrl } from "@/lib/chatLinks";
import { callTarget } from "@/app/(app)/requests/InterviewBox";
import { ChatLink } from "@/components/chat/ChatLink";
import { toast } from "@/components/kit";

/** The API's short reasons, said plainly. */
export function interviewError(e: unknown, fallback: string): string {
  const m = e instanceof ApiError ? e.message : "";
  if (/already a member/i.test(m)) return "This person is already in the group.";
  if (/cannot interview this user/i.test(m)) return "An interview with this person can't be opened.";
  if (/has not accepted the interview invitation/i.test(m)) return "They haven't accepted the interview invitation yet, so they can't be admitted.";
  if (/already decided/i.test(m)) return "This interview was already decided.";
  if (/already open/i.test(m)) return "Another admin already opened an interview with this person. They can decide it.";
  if (/group is full/i.test(m)) return "The group is full. Raise its member limit or make room first.";
  if (/group is archived/i.test(m)) return "This group is archived, so nobody can join it.";
  if (/can't be added|not possible between|cannot join this group|user not found/i.test(m)) return "This person can't be added to this group.";
  return fallback;
}

/** First wait before looking again while an interview's chat is still being made (the chat service was slow or down);
 * each next wait is twice as long, up to a minute. */
export const CHAT_POLL_MS = 4000;

/** Open (undecided) interviews for one group (null = do not load). While one has no chat yet the list refreshes
 * quietly, so its link appears without a page reload. */
export function useGroupInterviews(groupId: string | null) {
  const state = useOpenInterviews(groupId);
  const { data, fetching, reload } = state;
  const looks = useRef(0);
  const waiting = !!data?.some((iv) => !iv.conversation_id);
  useEffect(() => {
    if (!waiting) looks.current = 0;
    if (!waiting || fetching) return; // runs again after each answer, also a failed one, until the link is there
    const t = setTimeout(() => { looks.current += 1; reload(); }, Math.min(CHAT_POLL_MS * 2 ** looks.current, 60_000));
    return () => clearTimeout(t);
  }, [waiting, fetching, reload]);
  return state;
}

function useOpenInterviews(groupId: string | null) {
  return useApi(async () => (groupId ? (await requests.interviews()).filter((iv) => iv.kind === "group" && iv.group_id === groupId && iv.status !== "closed") : []), [groupId]);
}

export function GroupInterviews({ state, names, onDecided }: {
  state: ApiState<Interview[]>; names: Record<string, string>; onDecided: (admitted: boolean) => void;
}) {
  const list = state.data ?? [];
  if (state.error && !state.data) {
    return <p role="alert" className="small alert-error">Could not load interviews. <button type="button" className="btn btn-sm" onClick={state.reload}>Try again</button></p>;
  }
  if (list.length === 0) return null;
  return (
    <section aria-labelledby="gint-h" className="stack">
      <h3 id="gint-h" className="st-sub">Interviews in progress</h3>
      <ul className="mlist" aria-label="Interviews in progress">
        {list.map((iv) => (
          <InterviewRow key={iv.id} iv={iv} name={(iv.newcomer_id && names[iv.newcomer_id]) || "The newcomer"}
            onDone={(admitted) => { state.setData((cur) => (cur ?? []).filter((x) => x.id !== iv.id)); onDecided(admitted); }} />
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
          {iv.conversation_id ? <ChatLink url={channelUrl(iv.conversation_id)} newTab={null}>Open the interview chat</ChatLink>
            : <span className="muted">The interview chat is being opened…</span>}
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
