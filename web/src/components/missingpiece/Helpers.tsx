"use client";
// The author's side: who offered, one tap to a connect request or a group, and closing with who helped.
import Link from "next/link";
import { useState } from "react";
import { BottomSheet, EmptyState, ErrorState, SectionHeading, SegmentedControl, Select, Skeleton } from "@/components/kit";
import { groups } from "@/lib/api";
import { missingpiece, type Helper, type Outcome, type PieceRequest } from "@/lib/api/missingpiece";
import { invalidate } from "@/lib/queryCache";
import { useApi, type ApiState } from "@/lib/useApi";
import { ownGroups } from "@/components/datafinder/ownGroups";
import { errText, PersonLine, PlainText, useAct } from "./common";
import { OUTCOME_LABELS } from "./RequestCard";
import { ReportContent } from "@/components/ReportContent";

const NOTE_MAX = 600;

export function Helpers({ r, state }: { r: PieceRequest; state: ApiState<Helper[]> }) {
  const [open, setOpen] = useState<{ kind: "connect" | "group"; h: Helper } | null>(null);
  return (
    <section className="mp-section" aria-labelledby="mp-helpers">
      <SectionHeading id="mp-helpers" glyph="help">People who offered to help</SectionHeading>
      {state.error ? <ErrorState message={errText(new Error(state.error))} onRetry={state.reload} compact />
        : !state.data ? <Skeleton variant="row" count={2} label="Loading offers" />
          : !state.data.length ? <EmptyState compact glyph="wait" title="No offer yet"
            text={r.status === "open" ? `We asked ${r.asked ?? 0} so far. You get a notification as soon as someone offers, and after three days we ask a few more.` : "Nobody offered while it was open."} />
            : <ul className="mp-list">{state.data.map((h) => (
              <li key={h.user_id} className="card mp-card">
                <PersonLine id={h.user_id} name={h.display_name}>
                  {h.source === "board" ? "Found it on the open board" : h.source === "referral" ? `Suggested by ${h.referred_by_name ?? "someone we asked"}` : h.why}
                </PersonLine>
                <PlainText text={h.note} />
                <div><ReportContent surface="missingpiece:reply" id={h.reply_id} what="this note" /></div>
                <div className="mp-acts">
                  {h.connection === "none" && <button type="button" className="btn btn-primary btn-sm" onClick={() => setOpen({ kind: "connect", h })}>Connect</button>}
                  {h.connection === "pending" && <span className="small muted">Connect request sent. <Link href="/requests">See it</Link></span>}
                  {h.connection === "connected" && <Link className="btn btn-primary btn-sm" href="/chats" aria-label={`You are connected with ${h.display_name}: open chats`}>Open chats</Link>}
                  <button type="button" className="btn btn-sm" onClick={() => setOpen({ kind: "group", h })}>Invite to a group</button>
                </div>
              </li>))}</ul>}
      {open?.kind === "connect" && <ConnectHelper r={r} h={open.h} onClose={() => setOpen(null)} onDone={() => { setOpen(null); invalidate(["requests"]); state.reload(); }} />}
      {open?.kind === "group" && <InviteHelper r={r} h={open.h} onClose={() => setOpen(null)} />}
    </section>
  );
}

function ConnectHelper({ r, h, onClose, onDone }: { r: PieceRequest; h: Helper; onClose: () => void; onDone: () => void }) {
  const draft = useApi(() => missingpiece.connectDraft(r.id, h.user_id), [r.id, h.user_id]);
  const [typed, setNote] = useState<string | null>(null);
  const [busy, act] = useAct();
  const note = typed ?? draft.data?.message ?? "";
  return (
    <BottomSheet open onClose={onClose} title={`Connect with ${h.display_name}`} width={520} description="When they accept, a private chat opens for the two of you."
      footer={<div className="mp-acts"><button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button>
        <button type="submit" form="mp-connect" className="btn btn-primary" disabled={busy || draft.loading}>{busy ? "Sending…" : "Send request"}</button></div>}>
      <form id="mp-connect" onSubmit={async (e) => { e.preventDefault(); if (await act(() => missingpiece.connect(r.id, h.user_id, note.trim()), "Request sent.")) onDone(); }}>
        <div className="field"><label htmlFor="mp-connect-n">Note</label>
          <textarea id="mp-connect-n" rows={4} maxLength={NOTE_MAX} value={note} onChange={(e) => setNote(e.target.value)} /></div>
      </form>
    </BottomSheet>
  );
}

function InviteHelper({ r, h, onClose }: { r: PieceRequest; h: Helper; onClose: () => void }) {
  const mine = useApi(() => groups.mine(), []);
  const run = ownGroups(mine.data ?? []).filter((g) => g.my_role === "admin");
  const [picked, setPicked] = useState("");
  const group = picked || (run.some((g) => g.id === r.group_id) ? r.group_id! : run.length === 1 ? run[0]!.id : "");
  const [busy, act] = useAct();
  return (
    <BottomSheet open onClose={onClose} title={`Invite ${h.display_name} to a group`} width={520}
      description="They get an invitation and join only if they accept it."
      footer={<div className="mp-acts"><button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button>
        <button type="submit" form="mp-invite" className="btn btn-primary" disabled={busy || !group}>{busy ? "Inviting…" : "Send invitation"}</button></div>}>
      <form id="mp-invite" onSubmit={async (e) => { e.preventDefault(); if (await act(() => missingpiece.invite(r.id, h.user_id, group), `Invitation sent to ${h.display_name}.`)) onClose(); }}>
        {mine.error ? <p className="mp-err" role="alert">Your groups did not load. Close this and try again.</p>
          : mine.data && !run.length ? <p>You do not run a group yet. <Link href="/chats">Start one in Chats</Link>, then come back.</p>
            : <div className="field"><label htmlFor="mp-invite-g">Group</label>
              <Select id="mp-invite-g" value={group} onChange={setPicked} options={run.map((g) => ({ value: g.id, label: g.name }))} placeholder={mine.loading ? "Loading…" : "Choose a group you run"} /></div>}
      </form>
    </BottomSheet>
  );
}

/** Close: did it work, who helped, and a line for your own records. */
export function CloseSheet({ r, helpers, onClose, onDone }: { r: PieceRequest; helpers: Helper[]; onClose: () => void; onDone: () => void }) {
  const [outcome, setOutcome] = useState<Outcome>(helpers.length ? "solved" : "not_solved");
  const [who, setWho] = useState(helpers.length === 1 ? helpers[0]!.user_id : "");
  const [note, setNote] = useState("");
  const [busy, act] = useAct();
  return (
    <BottomSheet open onClose={onClose} title="Close this request" width={520} description="Nobody else is asked after this. You cannot open it again."
      footer={<div className="mp-acts"><button type="button" className="btn btn-ghost" onClick={onClose}>Keep it open</button>
        <button type="submit" form="mp-close" className="btn btn-primary" disabled={busy}>{busy ? "Closing…" : "Close request"}</button></div>}>
      <form id="mp-close" className="mp-form" onSubmit={async (e) => {
        e.preventDefault();
        if (await act(() => missingpiece.close(r.id, { helper_id: (outcome !== "not_solved" && who) || null, outcome, note: note.trim() }), "Closed.")) onDone();
      }}>
        <div className="field"><span id="mp-close-o">Did it work?</span>
          <SegmentedControl label="Did it work?" value={outcome} onChange={(v) => setOutcome(v as Outcome)}
            options={[{ value: "solved", label: "Yes" }, { value: "partly", label: "Partly" }, { value: "not_solved", label: "No" }]} />
          <span className="hint">{OUTCOME_LABELS[outcome]}. This is how we learn whether asking people works.</span></div>
        {helpers.length > 0 && outcome !== "not_solved" && (
          <div className="field"><label htmlFor="mp-close-w">Who helped?</label>
            <Select id="mp-close-w" value={who} onChange={setWho} options={[{ value: "", label: "Nobody here" }, ...helpers.map((h) => ({ value: h.user_id, label: h.display_name }))]} />
            <span className="hint">{who ? "We thank them for you." : "Pick the person who made the difference, if there was one."}</span></div>)}
        <div className="field"><label htmlFor="mp-close-n">What was the answer? (optional, only you see it)</label>
          <textarea id="mp-close-n" rows={3} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} /></div>
      </form>
    </BottomSheet>
  );
}
