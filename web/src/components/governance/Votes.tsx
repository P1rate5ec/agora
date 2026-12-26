"use client";
import { useState, type FormEvent } from "react";
import { BottomSheet, EmptyState, Select } from "@/components/kit";
import { ReportContent } from "@/components/ReportContent";
import { getSession } from "@/lib/auth/session";
import { StateTag } from "@/components/kit/Now";
import { Async } from "@/components/ui";
import { usePeople } from "@/components/evidence/PeoplePicker";
import { governance, type Choice, type Proposal, type Template } from "@/lib/api/governance";
import type { GroupMember } from "@/lib/api/groups";
import { formatAbsolute } from "@/lib/format";
import { When } from "@/lib/format/When";
import type { ApiState } from "@/lib/useApi";
import { useAction } from "@/components/deals/parts";
import { actionLabel, effect, proposalStatus, templateLabel, TEMPLATES } from "./words";

const CHOICES: [Choice, string][] = [["yes", "Vote yes"], ["no", "Vote no"], ["abstain", "Abstain"]];

/** The group's votes, the open ones first. Totals stay hidden while a vote is open (the server does not send them). */
export function Votes({ groupId, members, state, ask, onAsk }: {
  groupId: string; members: GroupMember[]; state: ApiState<Proposal[]>; /** The open form, or null. */ ask: Kind | null; onAsk: (k: Kind | null) => void;
}) {
  const names = new Map(members.map((m) => [m.user_id, m.display_name || "A member"]));
  return (
    <div className="stack">
      <div><button type="button" className="btn btn-primary" onClick={() => onAsk("custom")}>New proposal</button></div>
      <Async state={state} skeleton="card" empty={(l) => !l.length}
        emptyState={<EmptyState glyph="vote" title="No votes yet" text="Put a decision to the group. Everybody gets an alert and one vote." />}>
        {(list) => (
          <ul className="gov-list" aria-label="Votes">
            {[...list].sort((a, b) => Number(b.status === "open") - Number(a.status === "open")).map((p) => (
              <Vote key={p.id} p={p} by={names.get(p.proposer_id) ?? "A former member"} names={names} onVoted={state.reload} />
            ))}
          </ul>
        )}
      </Async>
      <NewProposal key={ask ?? "closed"} first={ask ?? "custom"} groupId={groupId} members={members} open={!!ask} onClose={() => onAsk(null)} onDone={() => { onAsk(null); state.reload(); }} />
    </div>
  );
}

function Vote({ p, by, names, onVoted }: { p: Proposal; by: string; names: Map<string, string>; onVoted: () => void }) {
  const a = useAction();
  const s = proposalStatus(p);
  const r = p.result;
  const did = effect(p);
  const who = p.action === "admit_member" ? names.get(String(p.payload.user_id ?? "")) : undefined;
  return (
    <li className="card stack">
      <div className="gov-head"><h2>{p.title}</h2><StateTag tone={s.tone}>{s.label}</StateTag></div>
      <p className="small muted">{actionLabel(p.action)} · asked by {by} · {p.status === "open"
        ? <>closes <time dateTime={p.closes_at}>{formatAbsolute(p.closes_at)}</time></> : <>closed <When at={p.closes_at} day /></>}</p>
      {p.action === "change_charter" && <p className="small">New rules: {templateLabel(p.payload.template)}.</p>}
      {who && <p className="small">About {who}.</p>}
      {p.status === "open" && !p.my_vote && (
        <div className="row" role="group" aria-label={`Your vote on ${p.title}`}>
          {CHOICES.map(([c, label]) => (
            <button key={c} type="button" className={`btn btn-sm${c === "yes" ? " btn-primary" : c === "abstain" ? " btn-ghost" : ""}`} disabled={a.busy}
              onClick={() => void a.run(() => governance.vote(p.id, c)).then((ok) => { if (ok) onVoted(); })}>{label}</button>
          ))}
        </div>
      )}
      {p.status === "open" && p.my_vote && <p className="small">You {p.my_vote === "abstain" ? "abstained" : `voted ${p.my_vote}`}. The result shows once voting ends.</p>}
      {r && <p className="small">{r.yes} yes, {r.no} no, {r.abstain} abstained. {r.voted} of {r.eligible} voted.</p>}
      {did && <p className="small">{did}</p>}
      {a.error && <p role="alert" className="alert alert-error">{a.error}</p>}
      <div><ReportContent surface="governance:proposal" id={p.id} what="this vote" mine={p.proposer_id === getSession()?.userId} /></div>
    </li>
  );
}

export type Kind = "custom" | "change_charter" | "admit_member";
const KINDS: { value: Kind; label: string }[] = [
  { value: "custom", label: "A decision" }, { value: "change_charter", label: "New voting rules" }, { value: "admit_member", label: "Let someone in" },
];

function NewProposal({ first, groupId, members, open, onClose, onDone }: { first: Kind; groupId: string; members: GroupMember[]; open: boolean; onClose: () => void; onDone: () => void }) {
  const [kind, setKind] = useState<Kind>(first);
  const [title, setTitle] = useState("");
  const [template, setTemplate] = useState<Template>("standard");
  const [person, setPerson] = useState("");
  const a = useAction();
  const people = usePeople(null);
  const inside = new Set(members.map((m) => m.user_id));
  const free = (people.data ?? []).filter((p) => !inside.has(p.user_id));
  const name = free.find((p) => p.user_id === person)?.name ?? "";
  // The two kinds that do something write their own title: it says exactly what the vote is about.
  const asked = kind === "custom" ? title.trim() : kind === "change_charter" ? `Change our voting rules to: ${templateLabel(template)}` : name ? `Let ${name} join the group` : "";
  async function submit(e: FormEvent) {
    e.preventDefault();
    const payload: Record<string, unknown> = kind === "change_charter" ? { template } : kind === "admit_member" ? { user_id: person } : {};
    if (await a.run(() => governance.propose(groupId, { action: kind, title: asked, payload }))) { setTitle(""); setPerson(""); onDone(); }
  }
  return (
    <BottomSheet open={open} onClose={onClose} title="New proposal">
      <form className="stack" aria-label="New proposal" onSubmit={(e) => void submit(e)}>
        <div className="field"><label htmlFor="gov-kind">What is it about?</label>
          <Select id="gov-kind" value={kind} onChange={(v) => setKind(v as Kind)} options={KINDS} /></div>
        {kind === "custom" && (
          <div className="field"><label htmlFor="gov-title">Your question, answered with yes or no</label>
            <input id="gov-title" value={title} onChange={(e) => setTitle(e.target.value)} required maxLength={300} placeholder="Shall we submit to the spring call?" />
            <span className="hint">Agora records the answer. Your group carries it out.</span></div>
        )}
        {kind === "change_charter" && (
          <div className="field"><label htmlFor="gov-template">New rules</label>
            <Select id="gov-template" value={template} onChange={(v) => setTemplate(v as Template)} options={TEMPLATES.map((t) => ({ value: t.value, label: t.label }))} />
            <span className="hint">{TEMPLATES.find((t) => t.value === template)!.hint}</span></div>
        )}
        {kind === "admit_member" && (
          <div className="field"><label htmlFor="gov-person">Who?</label>
            <Select id="gov-person" value={person} onChange={setPerson} disabled={!free.length}
              options={[{ value: "", label: people.loading ? "Loading…" : free.length ? "Choose someone" : "Nobody to choose" }, ...free.map((p) => ({ value: p.user_id, label: p.name }))]} />
            <span className="hint">People you are connected with. If the vote passes and they never asked to join, they get an invitation.</span></div>
        )}
        {a.error && <p role="alert" className="alert alert-error">{a.error}</p>}
        <div><button type="submit" className="btn btn-primary" disabled={a.busy || !asked}>{a.busy ? "Starting…" : "Start the vote"}</button></div>
      </form>
    </BottomSheet>
  );
}
