"use client";
import { useState, type FormEvent } from "react";
import { nearmiss, type Circle } from "@/lib/api/nearmiss";
import { useApi } from "@/lib/useApi";
import { toast } from "@/components/kit";
import { ConfirmButton } from "@/components/Confirm";
import { Async, EmptyState } from "@/components/ui";
import { GroupSearch } from "./GroupSearch";

export function CirclesTab({ groupId, admin }: { groupId: string; admin: boolean }) {
  const state = useApi(() => nearmiss.circles(groupId), [groupId]);
  const [name, setName] = useState("");
  const [code, setCode] = useState("");

  async function act(work: () => Promise<unknown>, done?: string) {
    try {
      await work();
      if (done) toast(done);
    } catch (err) {
      toast({ message: (err as Error).message, tone: "error" });
    }
    state.reload();
  }
  const create = (e: FormEvent) => {
    e.preventDefault();
    if (name.trim()) void act(async () => { await nearmiss.createCircle(groupId, name.trim()); setName(""); }, "Circle made.");
  };
  const join = (e: FormEvent) => {
    e.preventDefault();
    if (code.trim()) void act(async () => { await nearmiss.joinCircle(groupId, code.trim()); setCode(""); }, "Your group joined.");
  };

  return (
    <>
      <p className="small muted">A circle is a few groups that trust each other. Each group’s own admin decides whether to be in it.</p>
      <Async state={state} empty={(l) => l.length === 0} emptyState={<EmptyState k="group" title="No circles" text="Make one, or join with a code another group gave you." />}>
        {(list) => (
          <ul className="nmr-list" aria-label="Circles">
            {list.map((c) => <CircleCard key={c.id} c={c} groupId={groupId} admin={admin} act={act} />)}
          </ul>
        )}
      </Async>
      {admin ? (
        <div className="card stack">
          <form className="inline-ask" onSubmit={create} aria-label="Make a circle">
            <input aria-label="Name of a new circle" placeholder="Name of a new circle" maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
            <button type="submit" className="btn btn-sm btn-primary" disabled={!name.trim()}>Make circle</button>
          </form>
          <form className="inline-ask" onSubmit={join} aria-label="Join a circle">
            <input aria-label="Circle code" placeholder="Circle code" maxLength={64} autoComplete="off" value={code} onChange={(e) => setCode(e.target.value)} />
            <button type="submit" className="btn btn-sm" disabled={!code.trim()}>Join with code</button>
          </form>
        </div>
      ) : <p className="notice">Group admins make and join circles.</p>}
    </>
  );
}

function CircleCard({ c, groupId, admin, act }: {
  c: Circle; groupId: string; admin: boolean; act: (work: () => Promise<unknown>, done?: string) => Promise<void>;
}) {
  return (
    <li className="card stack">
      <h3 className="nmr-title">{c.name}</h3>
      <p className="small muted">{c.owner ? "Your group made it" : `Made by ${c.owner_name}`}</p>
      {c.status === "invited" ? (
        <>
          <p>{c.owner_name} invites your group.</p>
          {admin ? (
            <div className="row">
              <button type="button" className="btn btn-sm btn-primary" onClick={() => void act(() => nearmiss.respond(c.id, groupId, true), "Your group joined.")}>Accept</button>
              <button type="button" className="btn btn-sm" onClick={() => void act(() => nearmiss.respond(c.id, groupId, false))}>Decline</button>
            </div>
          ) : <p className="small muted">A group admin answers this.</p>}
        </>
      ) : (
        <>
          <ul className="nmr-list" aria-label={`Groups in ${c.name}`}>
            {c.groups.map((g) => (
              <li key={g.group_id} className="row">
                <span>{g.name}</span>{g.status === "invited" && <span className="tag">invited</span>}
                {c.owner && admin && g.group_id !== groupId && (
                  <ConfirmButton label="Remove" question={`Remove ${g.name}? What it shared here is deleted.`} yesLabel="Remove it"
                    onConfirm={() => act(() => nearmiss.removeGroup(c.id, g.group_id))} />
                )}
              </li>
            ))}
          </ul>
          {c.owner && admin && (
            <>
              <GroupSearch label="Invite a public group" action="Invite" exclude={c.groups.map((g) => g.group_id)}
                onPick={(g) => act(() => nearmiss.invite(c.id, g.id), "Invitation sent.")} />
              {c.join_code && <p className="small">Code for a private group’s admin: <code>{c.join_code}</code></p>}
              <div className="row">
                <button type="button" className="btn btn-sm" onClick={() => void act(() => nearmiss.newCode(c.id), "The old code no longer works.")}>New code</button>
                <ConfirmButton label="Delete circle" question="Delete the circle and everything shared in it?" yesLabel="Delete it"
                  onConfirm={() => act(() => nearmiss.deleteCircle(c.id))} />
              </div>
            </>
          )}
          {!c.owner && admin && (
            <div className="row">
              <ConfirmButton label="Leave circle" question="Leave? What your group shared here is deleted." yesLabel="Leave"
                onConfirm={() => act(() => nearmiss.leave(c.id, groupId))} />
            </div>
          )}
        </>
      )}
    </li>
  );
}
