"use client";
import Link from "next/link";
import { useState, type ReactNode } from "react";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { countryName } from "@/lib/format";
import { When } from "@/lib/format/When";
import { AddMoney } from "./AddMoney";
import { workspaces, type Enrolment, type WsEvent } from "./api";
import { ScriptReady } from "./ScriptReady";
import { CopyBox, Facts, Panel, Problem, nameOf, useAction, type TabProps } from "./Parts";
import { bytes, eventWords, isOver, isUp, money } from "./words";

export function OverviewTab(p: TabProps) {
  const { ws, role, reload } = p;
  const admin = role === "admin";
  const { busy, error, run } = useAction();
  const [script, setScript] = useState<Enrolment | null>(null);
  const own = ws.own_server;
  const report = own?.report;
  return (
    <div className="stack">
      {ws.end && !isOver(ws.state) && (
        <p className="alert alert-warning" role="status">{nameOf(p.members, ws.end.requested_by)} asked to {own ? "disconnect" : "end"} this workspace. {ws.end.how === "vote"
          ? "The group is voting on it." : "An admin has to confirm it in the danger zone."}</p>
      )}
      {ws.keys_changed_at && admin && (
        <p className="alert alert-warning" role="status">The admins or their keys changed. Make a new recovery bundle: see <Link href={`/workspaces?w=${encodeURIComponent(ws.id)}&tab=people`}>People and keys</Link>.</p>
      )}
      <Problem text={error} />
      {ws.url && (
        <Panel title="Open it" action={<a className="btn btn-primary" href={ws.url} target="_blank" rel="noreferrer">Open the workspace</a>}>
          <p className="small muted">{ws.access === "mesh" ? "It only opens on a device that is on the group's private network. Add yours under Devices." : "Sign in with the account a group admin made for you on the server."}</p>
        </Panel>
      )}
      {admin && ws.state === "failed" && (
        <Panel title="Try again" intro="A month that was already paid is used for the new try, not charged twice.">
          <div><button className="btn btn-primary" disabled={!!busy} onClick={() => run("retry", () => workspaces.retry(ws.id).then(reload), "Trying again")}>Try again</button></div>
        </Panel>
      )}
      {admin && ws.state === "paused" && (
        <Panel title="Switch the server on again" intro={`Takes ${money(ws.monthly_price_minor, ws.currency)} for the next 30 days from the group wallet.`}>
          <div className="row"><button className="btn btn-primary" disabled={!!busy} onClick={() => run("resume", async () => {
            const r = await workspaces.resume(ws.id);
            reload();
            if (!r.resumed) throw new Error(r.state === "failed" ? "The hosting provider no longer has the server. See the status above." : "The group wallet does not hold enough yet.");
          }, "The server is starting again")}>Switch on again</button></div>
        </Panel>
      )}
      {["awaiting_funds", "low_balance", "grace", "paused"].includes(ws.state) && <GroupMoney id={ws.id} state={ws.state} />}
      {admin && ws.state === "enrolling" && (script ? <ScriptReady made={script} /> : (
        <Panel title="Lost the install script?" intro="A new one replaces the old one, which then stops working.">
          <div><button className="btn" disabled={!!busy} onClick={() => run("script", async () => setScript(await workspaces.newScript(ws.id)))}>Make a new install script</button></div>
        </Panel>
      ))}
      {ws.os === "windows" && admin && isUp(ws.state) && <WindowsSignIn id={ws.id} />}
      <Panel title="About this workspace">
        <Facts items={[
          ["Apps", ws.template_label],
          ...(own ? [["Looked after by", own.declaration.administrator], ["Last report", own.last_heartbeat_at ? <When at={own.last_heartbeat_at} /> : "None yet"],
            ...(report?.disk_free_gb !== undefined ? [["Free disk space", bytes(report.disk_free_gb * 1024 ** 3)] as [string, string]] : []),
            ["Encrypted disk area", own.encrypted_volume ? "Yes" : "No, the group looks after its own disks"]] as [string, ReactNode][]
            : [["Place", countryName(ws.country) || ws.region], ["Price", `${money(ws.monthly_price_minor, ws.currency)} a month`], ["Runs at", ws.provider === "fake" ? "Pretend hosting provider (test)" : "A hosting provider"]] as [string, ReactNode][]),
          ["Reachable from", ws.access === "public" ? "The internet, with a sign-in" : ws.access === "mesh" ? "The group's private network only" : "Not set up yet"],
        ]} />
        {own && <p className="small muted">{own.agora_verifies_nothing}</p>}
        <p className="small muted">{ws.privacy}</p>
      </Panel>
      <History {...p} />
    </div>
  );
}

/** The wallet of the group as it is now, and a way to add what is missing. */
function GroupMoney({ id, state }: { id: string; state: string }) {
  const s = useApi(() => workspaces.costs(id), [id, state]);
  if (!s.data) return s.error ? <Problem text={s.error} /> : null;
  const c = s.data;
  return (
    <>
      <p className="small">In the group wallet: <strong>{money(c.balance_minor, c.currency)}</strong>. A month costs {money(c.monthly_price_minor, c.currency)}.</p>
      <AddMoney wsId={id} currency={c.currency} missing={Math.max(0, c.monthly_price_minor - c.balance_minor)} />
    </>
  );
}

function WindowsSignIn({ id }: { id: string }) {
  const s = useApi(() => workspaces.windowsSignIn(id), [id]);
  return (
    <Panel title="Sign in to Windows">
      <Async state={s} skeleton="line">{(d) => (
        <><p>Address for Remote Desktop: <strong>{d.address ?? "not known yet"}</strong></p>
          {d.sealed_credentials ? <CopyBox label="First sign-in, locked with the admins' keys" text={d.sealed_credentials} fileName="windows-sign-in.age" /> : <p>The first sign-in has not been sent yet. The operator adds it when the server is ready.</p>}
          <p className="small muted">{d.note}</p></>
      )}</Async>
    </Panel>
  );
}

function History({ ws, members }: TabProps) {
  const s = useApi(() => workspaces.events(ws.id), [ws.id, ws.state]);
  const [older, setOlder] = useState<WsEvent[]>([]);
  const [more, setMore] = useState<boolean | null>(null);
  const { busy, error, run } = useAction();
  return (
    <Panel title="History" intro="Every step and who took it. Everyone in the group can read this.">
      <Async state={s} skeleton="line" skeletonCount={4}>{(d) => {
        const all = [...older, ...d.events];
        return (
          <>
            <ul className="ws-list">{[...all].reverse().map((ev) => (
              <li key={ev.id}><span>{eventWords(ev)}</span><span className="small muted">{ev.actor_id === "deleted" ? "A deleted account" : nameOf(members, ev.actor_id)} · <When at={ev.at} /></span></li>
            ))}</ul>
            <Problem text={error} />
            {(more ?? d.more) && <div><button className="btn btn-sm" disabled={!!busy} onClick={() => run("older", async () => {
              const r = await workspaces.events(ws.id, all[0]!.id);
              setOlder([...r.events, ...older]);
              setMore(r.more);
            })}>Show older</button></div>}
          </>
        );
      }}</Async>
    </Panel>
  );
}
