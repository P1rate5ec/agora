"use client";
// The member's own assistant: set up, catch-up briefs, asking for a draft, and people it suggests.
import Link from "next/link";
import { useState } from "react";
import { agents, requests } from "@/lib/api";
import type { Brief } from "@/lib/api/agents";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { SegmentedControl } from "@/components/kit";
import { Select } from "@/components/kit/Select";
import { formatAbsolute } from "@/lib/format";
import { Card, Outcome, useRun } from "./shared";

export function SetUp({ onDone }: { onDone: () => void }) {
  const [name, setName] = useState("");
  const { busy, error, done, run } = useRun();
  return (
    <Card title="Set up your assistant" note="Give it a name, or leave it blank. It writes briefs and drafts for you; you approve anything it would send.">
      <form className="stack" onSubmit={(e) => { e.preventDefault(); void run(async () => { await agents.setUp(name.trim() || undefined); onDone(); }); }}>
        <div className="field"><label htmlFor="ai-name">Name (optional)</label><input id="ai-name" value={name} maxLength={100} onChange={(e) => setName(e.target.value)} /></div>
        <div className="row"><button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Working…" : "Set up my assistant"}</button></div>
        <Outcome error={error} done={done} />
      </form>
    </Card>
  );
}

export function Manage({ name, onDone }: { name: string; onDone: () => void }) {
  const [value, setValue] = useState(name);
  const { busy, error, done, run } = useRun();
  return (
    <details className="card small">
      <summary>{name}: rename or remove</summary>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); void run(async () => { await agents.rename(value.trim()); onDone(); }, "Renamed."); }}>
        <div className="field"><label htmlFor="ai-rename">Name</label><input id="ai-rename" value={value} required maxLength={100} onChange={(e) => setValue(e.target.value)} /></div>
        <div className="row">
          <button type="submit" className="btn btn-sm" disabled={busy || !value.trim()}>Save name</button>
          <ConfirmButton label="Remove my assistant" question="Remove it, with what it remembers and its waiting drafts?" yesLabel="Remove"
            onConfirm={async () => { await run(async () => { await agents.removePersonal(); onDone(); }); }} />
        </div>
        <Outcome error={error} done={done} />
      </form>
    </details>
  );
}

export function Briefs({ openId }: { openId: string | null }) {
  const list = useApi(() => agents.briefs());
  const [period, setPeriod] = useState<"daily" | "weekly">("weekly");
  const [shown, setShown] = useState<string | null>(openId);
  const [fresh, setFresh] = useState<Brief | null>(null);
  const { busy, error, done, run } = useRun();
  return (
    <Card title="Catch-up briefs" note="A summary of what happened in your groups that allow AI. Only you see it.">
      <div className="row">
        <SegmentedControl label="How far back" value={period} onChange={(v) => setPeriod(v as "daily" | "weekly")}
          options={[{ value: "daily", label: "Last day" }, { value: "weekly", label: "Last week" }]} />
        <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void run(async () => {
          const b = await agents.brief(period);
          setFresh(b);
          setShown(b.id);
          list.reload();
        })}>{busy ? "Writing…" : "Write a brief"}</button>
      </div>
      <Outcome error={error} done={done} />
      {fresh && !fresh.id && <p className="notice flush">{fresh.brief}</p>}
      {shown && <ReadBrief key={shown} id={shown} onDeleted={() => { setShown(null); setFresh(null); list.reload(); }} />}
      <Async state={list} empty={(d) => d.length === 0} emptyState={<p className="small muted flush">No briefs yet.</p>}>
        {(rows) => (
          <ul className="plain stack">
            {rows.map((b) => (
              <li key={b.id} className="spread">
                <span className="small">{b.period === "daily" ? "Daily" : "Weekly"} brief{b.created_at ? `, ${formatAbsolute(b.created_at)}` : ""}</span>
                <button type="button" className="btn btn-sm" aria-pressed={shown === b.id} onClick={() => setShown(shown === b.id ? null : b.id)}>{shown === b.id ? "Close" : "Read"}</button>
              </li>
            ))}
          </ul>
        )}
      </Async>
    </Card>
  );
}

function ReadBrief({ id, onDeleted }: { id: string; onDeleted: () => void }) {
  const brief = useApi(() => agents.readBrief(id), [id]);
  const { error, done, run } = useRun();
  return (
    <Async state={brief}>
      {(b) => (
        <div className="stack notice" role="region" aria-label="Brief">
          <p className="flush" style={{ whiteSpace: "pre-wrap" }}>{b.brief}</p>
          <div className="row">
            <ConfirmButton label="Delete brief" question="Delete this brief?" yesLabel="Delete"
              onConfirm={async () => { await run(async () => { await agents.deleteBrief(id); onDeleted(); }); }} />
          </div>
          <Outcome error={error} done={done} />
        </div>
      )}
    </Async>
  );
}

export function DraftForm({ onDone }: { onDone: () => void }) {
  const [kind, setKind] = useState<"post" | "intro_note">("post");
  const [group, setGroup] = useState("");
  const [person, setPerson] = useState("");
  const [topic, setTopic] = useState("");
  const [instructions, setInstructions] = useState("");
  const groups = useApi(() => agents.draftGroups());
  const people = useApi(() => requests.connections());
  const { busy, error, done, run } = useRun();
  const ready = kind === "post" ? !!group : !!person;
  return (
    <Card title="Ask for a draft" note="It writes; you read, change and approve it before anything is sent.">
      <form className="stack" onSubmit={(e) => {
        e.preventDefault();
        void run(async () => {
          await agents.draft(kind === "post" ? { kind, instructions, group_id: group, ...(topic.trim() ? { topic: topic.trim() } : {}) }
            : { kind, instructions, target_user_id: person });
          setInstructions("");
          onDone();
        }, "The draft is waiting in AI drafts.");
      }}>
        <SegmentedControl label="Kind of draft" value={kind} onChange={(v) => setKind(v as "post" | "intro_note")}
          options={[{ value: "post", label: "Group post" }, { value: "intro_note", label: "Intro note" }]} />
        {kind === "post" ? (
          <>
            <div className="field">
              <label htmlFor="draft-group">Group</label>
              <Select id="draft-group" value={group} onChange={setGroup} placeholder={groups.data && !groups.data.length ? "No group of yours allows AI drafts" : "Choose a group"}
                options={(groups.data ?? []).map((g) => ({ value: g.id, label: g.name }))} />
              {groups.error && <p className="small alert-error-text flush">{groups.error}</p>}
            </div>
            <div className="field"><label htmlFor="draft-topic">Topic (optional)</label><input id="draft-topic" value={topic} maxLength={200} onChange={(e) => setTopic(e.target.value)} /></div>
          </>
        ) : (
          <div className="field">
            <label htmlFor="draft-person">To</label>
            <Select id="draft-person" value={person} onChange={setPerson} placeholder={people.data && !people.data.length ? "You have no connections yet" : "Choose a person"}
              options={(people.data ?? []).map((c) => ({ value: c.user_id, label: c.display_name }))} />
          </div>
        )}
        <div className="field">
          <label htmlFor="draft-what">What should it say?</label>
          <textarea id="draft-what" rows={3} value={instructions} maxLength={4000} onChange={(e) => setInstructions(e.target.value)} />
        </div>
        <div className="row">
          <button type="submit" className="btn btn-primary" disabled={busy || !ready}>{busy ? "Writing…" : "Draft it"}</button>
          <Link href="/approvals" className="btn btn-ghost">See AI drafts</Link>
        </div>
        <Outcome error={error} done={done} />
      </form>
    </Card>
  );
}

export function Suggestions() {
  const [asked, setAsked] = useState(false);
  return (
    <Card title="People it suggests" note="From your profile and what you work on. Nothing is sent to them.">
      {asked ? <SuggestionList /> : <div className="row"><button type="button" className="btn" onClick={() => setAsked(true)}>Suggest people</button></div>}
    </Card>
  );
}

function SuggestionList() {
  const list = useApi(() => agents.suggestions());
  return (
    <Async state={list} empty={(d) => d.length === 0} emptyState={<p className="small muted flush">No suggestions right now.</p>}>
      {(rows) => (
        <ul className="plain stack">
          {rows.map((s) => (
            <li key={s.user_id}>
              <Link href={`/profile/${encodeURIComponent(s.user_id)}`}><strong>{s.name}</strong></Link>
              <p className="small muted flush">{s.why}</p>
            </li>
          ))}
        </ul>
      )}
    </Async>
  );
}
