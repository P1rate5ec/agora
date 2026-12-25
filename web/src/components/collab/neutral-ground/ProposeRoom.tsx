"use client";
// Propose a room: your group, the other side (a public group, or a person you are connected with), what it is for, how
// long it lives, and whether both groups approve every program.
import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { groups, type Group } from "@/lib/api/groups";
import { requests } from "@/lib/api/requests";
import { useApi } from "@/lib/useApi";
import { EmptyState, ErrorState, SegmentedControl, Select, Skeleton, SwitchRow } from "@/components/kit";
import { ng, type Room } from "./client";
import { HonestNote, Problem, useAction } from "./parts";

const DAYS = [3, 7, 14, 30];

export function ProposeRoom({ onDone, onCancel }: { onDone: (r: Room) => void; onCancel: () => void }) {
  const mine = useApi(() => groups.mine(), []);
  if (mine.error) return <ErrorState message={mine.error} onRetry={mine.reload} />;
  if (!mine.data) return <Skeleton variant="field" count={3} label="Loading your groups" />;
  const admin = mine.data.filter((g) => g.my_role === "admin");
  if (!admin.length) {
    return <EmptyState glyph="middle" title="You need a group first" text="Only an admin of a group can propose a room. Create a group, or ask an admin of yours."
      actions={[{ label: "Go to groups", href: "/chats" }, { label: "Back", onClick: onCancel }]} />;
  }
  return <Form admin={admin} mineIds={mine.data.map((g) => g.id)} onDone={onDone} onCancel={onCancel} />;
}

function Form({ admin, mineIds, onDone, onCancel }: { admin: Group[]; mineIds: string[]; onDone: (r: Room) => void; onCancel: () => void }) {
  const [group, setGroup] = useState(admin[0]!.id);
  const [kind, setKind] = useState("group");
  const [target, setTarget] = useState("");
  const [purpose, setPurpose] = useState("");
  const [days, setDays] = useState("14");
  const [approval, setApproval] = useState(true);
  const { busy, error, setError, act } = useAction();

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!target) return setError(kind === "group" ? "Choose the other group." : "Choose a person.");
    if (!purpose.trim()) return setError("Say what the room is for, so the other group can decide.");
    void act("propose", async () => onDone(await ng.propose({ group_a_id: group, purpose: purpose.trim(), ttl_days: Number(days), run_approval: approval,
      ...(kind === "group" ? { group_b_id: target } : { invite_user_id: target }) })));
  }
  return (
    <form className="card stack" onSubmit={submit} aria-labelledby="ng-propose" noValidate>
      <h2 id="ng-propose">Propose a room</h2>
      <HonestNote />
      <div className="field"><label htmlFor="ng-mine">Your group</label>
        <Select id="ng-mine" value={group} onChange={setGroup} options={admin.map((g) => ({ value: g.id, label: g.name }))} />
      </div>
      <div className="field"><span className="hint" id="ng-kind">Who do you want to work with?</span>
        <SegmentedControl label="Who do you want to work with?" value={kind} onChange={(v) => { setKind(v); setTarget(""); }}
          options={[{ value: "group", label: "A public group" }, { value: "person", label: "A person I know" }]} />
      </div>
      {kind === "group" ? <GroupPick value={target} onChange={setTarget} mineIds={mineIds} /> : <PersonPick value={target} onChange={setTarget} />}
      <div className="field"><label htmlFor="ng-purpose">What is the room for?</label>
        <textarea id="ng-purpose" rows={4} maxLength={2000} value={purpose} onChange={(e) => setPurpose(e.target.value)} aria-describedby="ng-purpose-h"
          placeholder="Example: find out how many samples we have in common, without showing each other the lists." />
        <p className="hint" id="ng-purpose-h">The other group reads this before it answers.</p>
      </div>
      <div className="field"><label htmlFor="ng-days">The room is wiped after</label>
        <Select id="ng-days" value={days} onChange={setDays} options={DAYS.map((d) => ({ value: String(d), label: `${d} days` }))} />
        <p className="hint">Counted from the day the other group accepts. Either group can wipe it earlier.</p>
      </div>
      <SwitchRow label="Both groups approve every program" checked={approval} onChange={(e) => setApproval(e.target.checked)}
        hint={approval ? "A program runs only after an admin of each group has read and approved it."
          : "One admin of either group can run any program on both groups’ files. The other group still has to sign before a result leaves. This cannot be changed later."} />
      <Problem text={error} />
      <div className="row">
        <button type="submit" className="btn btn-primary" disabled={busy !== null}>{busy ? "Sending…" : "Send the proposal"}</button>
        <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

function GroupPick({ value, onChange, mineIds }: { value: string; onChange: (v: string) => void; mineIds: string[] }) {
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setQ(text.trim()), 200);
    return () => clearTimeout(t);
  }, [text]);
  const found = useApi(() => groups.explore(q), [q]);
  const list = (found.data?.groups ?? []).filter((g) => !mineIds.includes(g.id));
  return (
    <fieldset className="field" style={{ border: 0, padding: 0, margin: 0 }}>
      <legend style={{ padding: 0, marginBottom: 6 }}>The other group</legend>
      <input type="search" aria-label="Search public groups" placeholder="Search public groups" value={text}
        onChange={(e) => { setText(e.target.value); onChange(""); }} />
      {found.error ? <ErrorState compact message={found.error} onRetry={found.reload} />
        : found.loading ? <Skeleton variant="row" count={2} label="Loading groups" />
        : list.length === 0 ? <p className="hint">No public group found. For a private group, choose “A person I know” and invite one of its admins.</p>
        : list.map((g) => (
          <label key={g.id} className="check" style={{ minHeight: 44 }}>
            <input type="radio" name="ng-other" value={g.id} checked={value === g.id} onChange={() => onChange(g.id)} />
            <span><strong>{g.name}</strong><br /><span className="small muted">{g.member_count} {g.member_count === 1 ? "member" : "members"}{g.description ? ` · ${g.description}` : ""}</span></span>
          </label>
        ))}
    </fieldset>
  );
}

function PersonPick({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const people = useApi(() => requests.connections(), []);
  if (people.error) return <ErrorState compact message={people.error} onRetry={people.reload} />;
  if (!people.data) return <Skeleton variant="field" label="Loading your connections" />;
  if (!people.data.length) return <p className="notice">You have no connections yet. <Link href="/discover">Find people</Link> and connect first.</p>;
  return (
    <div className="field"><label htmlFor="ng-person">The person</label>
      <Select id="ng-person" value={value} onChange={onChange}
        options={[{ value: "", label: "Choose a person" }, ...people.data.map((p) => ({ value: p.user_id, label: p.display_name }))]} />
      <p className="hint">Someone you are connected with. They choose which of the groups they lead takes part.</p>
    </div>
  );
}
