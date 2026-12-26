"use client";
import Link from "next/link";
import { useId, useState } from "react";
import { ConfirmButton } from "@/components/Confirm";
import { workspaces } from "./api";
import { Panel, Problem, nameOf, useAction, type TabProps } from "./Parts";
import { Votes } from "./Votes";

export function DangerTab({ ws, role, groupName, members, reload }: TabProps) {
  const id = useId();
  const [typed, setTyped] = useState("");
  const { busy, error, run, setError } = useAction();
  const own = ws.provider === "own_server";
  const act = async (name: string, fn: () => Promise<unknown>, done: string) => { if (await run(name, fn, done)) reload(); };
  const voting = ws.end?.how === "vote" && (
    <>
      <p role="status" className="alert alert-warning">{nameOf(members, ws.end.requested_by)} asked for this and the group is voting. If the vote passes, it happens at once.</p>
      <Votes ws={ws} about="workspaces.end" onVoted={reload} />
    </>
  );
  if (role !== "admin") return <Panel title={own ? "Disconnect the server" : "End the workspace"}>{voting}<p>Only a group admin can start this. To keep your files, ask for a copy under <Link href={`/workspaces?w=${encodeURIComponent(ws.id)}&tab=people`}>People and keys</Link>.</p></Panel>;
  const what = own
    ? <p>Agora forgets this machine. Nothing on it is changed or deleted. Shared files that Agora keeps for this workspace (the Storage tab) are deleted, and everyone&rsquo;s devices leave the private network.</p>
    : <p>The server, its disk, every saved copy and the shared files are deleted for good. <strong>Nobody can bring them back.</strong> Save what you need first. The rest of a paid month is not paid back.</p>;
  return (
    <Panel title={own ? "Disconnect the server" : "End the workspace"}>
      {what}
      {!ws.end && <div><ConfirmButton className="" label={own ? "Ask to disconnect" : "Ask to end the workspace"} yesLabel="Yes, ask" question="Nothing is deleted yet: the next step confirms it."
        onConfirm={() => act("end", () => workspaces.end(ws.id), "Asked. Nothing is deleted yet")} /></div>}
      {voting}
      {ws.end?.how === "name" && (own ? (
        <div><ConfirmButton className="" label="Disconnect now" yesLabel="Disconnect" question="Disconnect this server from Agora?" onConfirm={() => act("detach", () => workspaces.endConfirm(ws.id, groupName), "Disconnected")} /></div>
      ) : (
        <form className="stack" aria-label="Confirm the wipe" onSubmit={(ev) => {
          ev.preventDefault();
          if (typed !== groupName) return setError("That is not the exact name of the group.");
          void act("wipe", () => workspaces.endConfirm(ws.id, typed), "The server is being wiped");
        }}>
          <div className="field"><label htmlFor={`${id}-n`}>To delete everything now, type the group&rsquo;s name: <strong>{groupName}</strong></label>
            <input id={`${id}-n`} value={typed} autoComplete="off" onChange={(ev) => setTyped(ev.target.value)} /></div>
          <div><button className="btn btn-danger" disabled={!!busy || !typed}>Delete the server and everything on it</button></div>
        </form>
      ))}
      {ws.end && <div><button className="btn" disabled={!!busy} onClick={() => act("cancel", () => workspaces.endCancel(ws.id), "Withdrawn")}>Withdraw the request</button></div>}
      <Problem text={error} />
    </Panel>
  );
}
