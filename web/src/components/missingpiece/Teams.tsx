"use client";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { ListInput } from "@/components/ListInput";
import { CardTitle, EmptyState, ErrorState, Select, Skeleton } from "@/components/kit";
import { StatusTag } from "@/components/ui";
import { formatDay } from "@/lib/format";
import { When } from "@/lib/format/When";
import { opportunities, type OppKind } from "@/lib/api/missingpiece";
import { invalidate } from "@/lib/queryCache";
import { useApi } from "@/lib/useApi";
import { errText, OutLink, PersonLine, useAct } from "./common";
import { OPP_KIND_LABELS } from "./OpportunityCard";
import { ReceivedAsks, SentAsks } from "./TeamAsks";

/** What waits for my answer: invites to a team, and private asks whether I would be interested. */
export function TeamInvites() {
  const state = useApi(() => opportunities.invites(), []);
  const asks = useApi(() => opportunities.asksReceived(), []);
  const [busy, act] = useAct();
  const failed = state.error ?? asks.error;
  if (failed) return <ErrorState message={errText(new Error(failed))} onRetry={() => { state.reload(); asks.reload(); }} />;
  if (!state.data || !asks.data) return <Skeleton variant="card" count={2} label="Loading invites" />;
  if (!state.data.length && !asks.data.length) return <EmptyState glyph="group" title="No team invites" text="When someone wants you on a team for a call, you answer here. A full profile helps them find you." actions={[{ label: "Edit your profile", href: "/profile/edit" }]} />;
  const answer = async (id: string, yes: boolean, who: string) => {
    if (await act(() => opportunities.answer(id, yes), yes ? `You joined ${who}'s team. Its group is in Chats.` : "Declined. They see it in their team list.")) { invalidate(["groups"]); state.reload(); }
  };
  return (
    <div className="mp">
    {state.data.length > 0 && <ul className="mp-list" aria-label="Team invites">{state.data.map((i) => (
      <li key={i.invite_id} className="card mp-card">
        <PersonLine id={i.inviter_id} name={i.inviter_name}>wants you on a team · <When at={i.created_at} /></PersonLine>
        <CardTitle as="h2">{i.opportunity_title || "A shared project"}</CardTitle>
        <p className="mp-meta">{i.opportunity_kind && OPP_KIND_LABELS[i.opportunity_kind]}{i.deadline && <> · deadline <When at={i.deadline} day /></>}</p>
        {i.url && <p className="mp-text"><OutLink url={i.url} label="Read the call" /></p>}
        <div className="mp-acts">
          <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={() => answer(i.invite_id, true, i.inviter_name)}>Join the team</button>
          <button type="button" className="btn btn-sm" disabled={busy} onClick={() => answer(i.invite_id, false, i.inviter_name)}>Decline</button>
        </div>
      </li>))}</ul>}
    <ReceivedAsks items={asks.data} onChange={asks.reload} />
    </div>
  );
}

const ANSWER = { invited: "Waiting", accepted: "Joined", declined: "Said no" } as const;
export function MyTeams({ onFind }: { onFind: () => void }) {
  const state = useApi(() => opportunities.teams(), []);
  const asks = useApi(() => opportunities.asksSent(), []);
  const reload = () => { state.reload(); asks.reload(); };
  const failed = state.error ?? asks.error;
  if (failed) return <ErrorState message={errText(new Error(failed))} onRetry={reload} />;
  if (!state.data || !asks.data) return <Skeleton variant="card" count={2} label="Loading your teams" />;
  if (!state.data.length && !asks.data.length) return <EmptyState glyph="group" title="You have not started a team" text="Pick a call, choose people who fit, and we make a group for you." actions={[{ label: "See open calls", onClick: onFind }]} />;
  return (
    <div className="mp">
    <SentAsks items={asks.data} onChange={reload} />
    {state.data.length > 0 && <ul className="mp-list" aria-label="Your teams">{state.data.map((t) => (
      <li key={t.group_id} className="card mp-card">
        <CardTitle as="h2"><Link href={`/chats/${encodeURIComponent(t.group_id)}`}>{t.name}</Link></CardTitle>
        <p className="mp-meta">{t.opportunity_title && `For ${t.opportunity_title} · `}started <When at={t.created_at} /></p>
        <ul className="mp-list" aria-label={`People asked for ${t.name}`}>{t.people.map((p) => (
          <li key={p.user_id} className="mp-row"><PersonLine id={p.user_id} name={p.display_name} />
            <StatusTag status={p.status === "invited" ? "pending" : p.status} label={ANSWER[p.status] ?? "Waiting"} /></li>))}</ul>
      </li>))}</ul>}
    </div>
  );
}

export function ShareOpportunity({ onDone }: { onDone: () => void }) {
  const [kind, setKind] = useState<OppKind>("grant");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [fields, setFields] = useState<string[]>([]);
  const [deadline, setDeadline] = useState("");
  const [url, setUrl] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, act] = useAct();
  function submit(e: FormEvent) {
    e.preventDefault();
    if (!title.trim()) return setErr("Give it a title.");
    if (url.trim() && !/^https?:\/\//i.test(url.trim())) return setErr("The link must start with https://");
    if (deadline && new Date(`${deadline}T23:59:59`) < new Date()) return setErr(`${formatDay(deadline)} has already passed.`);
    setErr(null);
    void act(() => opportunities.create({ kind, title: title.trim(), description: description.trim(), fields, deadline: deadline || null, url: url.trim() }), "Shared. Members whose work fits see it first.")
      .then((worked) => { if (worked) onDone(); });
  }
  return (
    <form className="mp-form" onSubmit={submit} aria-label="Share an opportunity" noValidate>
      <div className="mp-two">
        <div className="field"><label htmlFor="op-kind">What is it?</label>
          <Select id="op-kind" value={kind} onChange={(v) => setKind(v as OppKind)} options={Object.entries(OPP_KIND_LABELS).map(([value, label]) => ({ value, label }))} /></div>
        <div className="field"><label htmlFor="op-deadline">Deadline (optional)</label>
          <input id="op-deadline" type="date" value={deadline} onChange={(e) => setDeadline(e.target.value)} /></div>
      </div>
      <div className="field"><label htmlFor="op-title">Title</label><input id="op-title" name="title" value={title} maxLength={300} required onChange={(e) => setTitle(e.target.value)} /></div>
      <div className="field"><label htmlFor="op-desc">What is it about, and who should apply?</label>
        <textarea id="op-desc" rows={5} value={description} maxLength={5000} onChange={(e) => setDescription(e.target.value)} /></div>
      <ListInput id="op-fields" label="Fields" hint="Helps us show it to the right people" value={fields} onChange={setFields} max={20} />
      <div className="field"><label htmlFor="op-url">Link (optional)</label>
        <input id="op-url" name="url" type="url" inputMode="url" value={url} maxLength={1000} onChange={(e) => setUrl(e.target.value)} placeholder="https://" /></div>
      {err && <p className="mp-err" role="alert">{err}</p>}
      <div className="mp-acts"><button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Sharing…" : "Share it"}</button></div>
    </form>
  );
}
