"use client";
import { StatusTag } from "@/components/ui";
import Link from "next/link";
import { useState } from "react";
import { handover, type Match, type Project } from "@/lib/api/handover";
import { useApi } from "@/lib/useApi";
import { GroupPicker } from "@/components/FeatureScreen";
import { ConfirmButton } from "@/components/Confirm";
import { ListInput } from "@/components/ListInput";
import { Skeleton, ErrorState, EmptyState } from "@/components/kit";
import { DIVIDED, PLAIN_LIST, Problem, useAction } from "./common";

const PROJECT_STATUS = { open: "Looking for someone", agreed: "Agreed", closed: "Closed" } as const;
const MATCH_STATUS: Record<Match["status"], string> = {
  offered: "Asked", interested: "Interested", terms_proposed: "Waiting for their answer to your terms", agreed: "Agreed",
  declined: "Said no", closed: "Closed", ended: "Ended",
};

export function ListProject({ groupId, onDone }: { groupId: string; onDone: () => void }) {
  const [title, setTitle] = useState("");
  const [summary, setSummary] = useState("");
  const [skills, setSkills] = useState<string[]>([]);
  const [credit, setCredit] = useState("");
  const [rights, setRights] = useState(false);
  const [board, setBoard] = useState(false);
  const { busy, error, run } = useAction();
  return (
    <form className="stack" aria-label="List a stalled project" onSubmit={(e) => {
      e.preventDefault();
      void run(async () => {
        await handover.listProject(groupId, { title, summary, skills, credit_offered: credit, rights_confirmed: rights, on_board: board });
        onDone();
      });
    }}>
      <div className="field">
        <label htmlFor="ho-title">Title</label>
        <input id="ho-title" required maxLength={300} value={title} onChange={(e) => setTitle(e.target.value)} />
        <p className="hint">Private until terms are agreed.</p>
      </div>
      <div className="field">
        <label htmlFor="ho-summary">Where it stands</label>
        <textarea id="ho-summary" rows={4} maxLength={5000} value={summary} onChange={(e) => setSummary(e.target.value)} />
        <p className="hint">Private until terms are agreed.</p>
      </div>
      <ListInput id="ho-skills" label="Skills needed" value={skills} onChange={setSkills} max={15}
        hint="Shown to people before anything is agreed, so do not name the project here." />
      <div className="field">
        <label htmlFor="ho-credit">Credit offered</label>
        <input id="ho-credit" required maxLength={1000} value={credit} onChange={(e) => setCredit(e.target.value)} />
        <p className="hint">Also shown beforehand. For example: first authorship on the paper.</p>
      </div>
      <label className="check"><input type="checkbox" checked={board} onChange={(e) => setBoard(e.target.checked)} />
        Also show the anonymous description on the open board</label>
      <label className="check"><input type="checkbox" required checked={rights} onChange={(e) => setRights(e.target.checked)} />
        I may offer this work: our group, and any funder or institution, allow it</label>
      <Problem text={error} />
      <div><button type="submit" className="btn btn-primary" disabled={busy || !rights}>List project</button></div>
    </form>
  );
}

function MatchRow({ p, m, onDone }: { p: Project; m: Match; onDone: () => void }) {
  const [terms, setTerms] = useState(m.terms ?? "");
  const [writing, setWriting] = useState(false);
  const { busy, error, run } = useAction();
  const live = p.status === "open" && (m.status === "interested" || m.status === "terms_proposed");
  return (
    <li className="stack">
      <div className="spread">
        <span><Link href={`/profile/${m.user_id}`}>{m.name}</Link> <StatusTag status={m.status} label={MATCH_STATUS[m.status]} /></span>
        {live && p.can_manage && (
          <span className="row">
            <button type="button" className="btn btn-sm btn-primary" aria-expanded={writing} onClick={() => setWriting((w) => !w)}>
              {m.status === "terms_proposed" ? "Change terms" : "Offer terms"}
            </button>
            <ConfirmButton label="Decline" question={`Close the offer to ${m.name}?`} yesLabel="Yes, decline"
              onConfirm={async () => { if (await run(() => handover.declineMatch(p.id, m.id))) onDone(); }} />
          </span>
        )}
      </div>
      {m.terms && <p className="small" style={{ margin: 0 }}>Terms: {m.terms}</p>}
      {writing && live && (
        <form className="stack" aria-label={`Terms for ${m.name}`} onSubmit={(e) => {
          e.preventDefault();
          void run(async () => { await handover.sendTerms(p.id, m.id, terms); setWriting(false); onDone(); });
        }}>
          <div className="field">
            <label htmlFor={`terms-${m.id}`}>Credit terms</label>
            <textarea id={`terms-${m.id}`} rows={3} required maxLength={2000} value={terms} onChange={(e) => setTerms(e.target.value)} />
            <p className="hint">What they get for finishing it. Once accepted, this is kept on record for both sides.</p>
          </div>
          <div><button type="submit" className="btn btn-sm btn-primary" disabled={busy || !terms.trim()}>Send terms</button></div>
        </form>
      )}
      <Problem text={error} />
    </li>
  );
}

function ProjectCard({ p, onDone }: { p: Project; onDone: () => void }) {
  const { busy, error, run } = useAction();
  const [found, setFound] = useState<number | null>(null);
  return (
    <div className="stack">
      <div className="spread">
        <h3 style={{ margin: 0 }}>{p.title}</h3>
        <StatusTag status={p.status} label={PROJECT_STATUS[p.status]} />
      </div>
      {p.summary && <p style={{ margin: 0, whiteSpace: "pre-wrap" }}>{p.summary}</p>}
      <p className="small muted" style={{ margin: 0 }}>
        Credit offered: {p.credit_offered}{p.skills.length ? ` · Needs: ${p.skills.join(", ")}` : ""}
        {` · Asked ${p.offered_count} ${p.offered_count === 1 ? "person" : "people"}`}{p.on_board ? " · On the open board" : ""}
      </p>
      {p.matches.length > 0 && (
        <ul className="stack" style={PLAIN_LIST} aria-label={`People for ${p.title}`}>
          {p.matches.map((m) => <MatchRow key={m.id} p={p} m={m} onDone={onDone} />)}
        </ul>
      )}
      {found !== null && <p role="status" className="small">{found ? `Asked ${found} more ${found === 1 ? "person" : "people"}. Their names appear here if they are interested.` : "Nobody new to ask right now."}</p>}
      <Problem text={error} />
      <div className="row">
        {p.status === "open" && (
          <button type="button" className="btn btn-sm" disabled={busy}
            onClick={() => void run(async () => { setFound((await handover.match(p.id)).new_offers ?? 0); onDone(); })}>Find people</button>
        )}
        {p.can_manage && p.status !== "closed" && (
          <ConfirmButton label="Close listing" question="Close this listing? Open offers end." yesLabel="Yes, close"
            onConfirm={async () => { if (await run(() => handover.close(p.id))) onDone(); }} />
        )}
        {p.can_manage && p.status !== "open" && (
          <ConfirmButton label="Reopen" danger={false} question="Look for someone again?" yesLabel="Yes, reopen"
            onConfirm={async () => { if (await run(() => handover.reopen(p.id))) onDone(); }} />
        )}
      </div>
    </div>
  );
}

function GroupProjects({ groupId }: { groupId: string }) {
  const state = useApi(() => handover.projects(groupId), [groupId]);
  const [adding, setAdding] = useState(false);
  return (
    <div className="stack">
      <div><button type="button" className="btn btn-sm" aria-expanded={adding} onClick={() => setAdding((a) => !a)}>{adding ? "Cancel" : "List a stalled project"}</button></div>
      {adding && <ListProject groupId={groupId} onDone={() => { setAdding(false); state.reload(); }} />}
      {state.error ? <ErrorState message={state.error} onRetry={state.reload} />
        : state.loading || !state.data ? <Skeleton variant="row" count={2} label="Loading projects" />
        : state.data.length === 0 ? <EmptyState compact text="This group has not listed anything." />
        : (
          <ul className="stack" style={PLAIN_LIST}>
            {state.data.map((p, i) => <li key={p.id} style={DIVIDED(i)}><ProjectCard p={p} onDone={state.reload} /></li>)}
          </ul>
        )}
    </div>
  );
}

export function Projects({ group = "" }: { group?: string }) {
  const [gid, setGid] = useState(group);
  return (
    <section className="card stack" aria-label="Our stalled projects">
      <h2>Our stalled projects</h2>
      <GroupPicker value={gid} onChange={setGid} />
      {gid ? <GroupProjects key={gid} groupId={gid} /> : <p className="muted">Choose a group to list work that needs someone to finish it.</p>}
    </section>
  );
}
