"use client";
import { useState } from "react";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { When } from "@/lib/format/When";
import { workspaces, type FileToApply } from "./api";
import { KeyMaker, type KeyChoice } from "./KeyMaker";
import { CopyBox, Panel, Problem, nameOf, people, useAction, type TabProps } from "./Parts";

const NO_KEY: KeyChoice = { publicKey: "", ready: false, why: "Make a key or paste your public key" };

export function PeopleTab(p: TabProps) {
  const { ws, me, role, members, reload } = p;
  const admin = role === "admin";
  const humans = people(members);
  const mine = ws.admin_keys.find((k) => k.user_id === me);
  const without = humans.filter((m) => m.role === "admin" && !ws.admin_keys.some((k) => k.user_id === m.user_id));
  const { busy, error, run, setError } = useAction();
  const [adding, setAdding] = useState(false);
  const [key, setKey] = useState(NO_KEY);

  async function save() {
    if (!key.ready) return setError(`${key.why}.`);
    if (await run("key", () => workspaces.setKey(ws.id, key.publicKey), "Your key is registered")) { setAdding(false); reload(); }
  }
  return (
    <div className="stack">
      <Panel title="Who can use it"><p>All {humans.length} people in the group. Someone who leaves the group loses their devices on the private network, their key and their storage access.
        Accounts inside the server&rsquo;s own apps are separate: a group admin removes those there.</p></Panel>
      <Panel title="Admin keys" intro="Only these keys open the server's recovery bundle: its passwords and the key of its disk. Agora has none of them.">
        <ul className="ws-list">{ws.admin_keys.map((k) => (
          <li key={k.user_id}><span><strong>{nameOf(members, k.user_id)}</strong>{k.user_id === me && " (you)"}<br /><span className="small muted">Key fingerprint {k.fingerprint}</span></span>
            {admin && ws.admin_keys.length > 1 && (
              <ConfirmButton label="Remove" yesLabel="Remove the key" question={k.user_id === me ? "Remove your key? New recovery bundles will not open with it." : "Remove this key? New recovery bundles will not open with it."}
                onConfirm={async () => { if (await run("rm", () => workspaces.removeKey(ws.id, k.user_id), "Key removed")) reload(); }} />
            )}</li>
        ))}</ul>
        {without.length > 0 && <p className="small muted">Admins without a key: {without.map((m) => m.display_name).join(", ")}. Each admin adds their own.</p>}
        {ws.admin_keys.length === 1 && <p className="alert alert-warning">Only one key can open the recovery bundle. If it is lost, nobody can open the server&rsquo;s disk after a restart. Ask a second admin to add theirs.</p>}
        <Problem text={error} />
        {admin && !adding && <div><button className="btn" onClick={() => setAdding(true)}>{mine ? "Replace my key" : "Add my key"}</button></div>}
        {admin && adding && (
          <div className="stack"><KeyMaker onChange={setKey} />
            <div className="row"><button className="btn btn-primary" disabled={!!busy} onClick={save}>Register this key</button>
              <button className="btn btn-ghost" onClick={() => { setAdding(false); setKey(NO_KEY); setError(null); }}>Cancel</button></div></div>
        )}
      </Panel>
      {admin && ws.keys_changed_at && ws.os !== "windows" && <Rekey {...p} />}
      <Recovery {...p} />
      <Exports {...p} />
    </div>
  );
}

function Rekey({ ws, reload }: TabProps) {
  const [file, setFile] = useState<FileToApply | null>(null);
  const { busy, error, run } = useAction();
  return (
    <Panel title="Make a new recovery bundle" intro="The admins or their keys changed. Until this is done, the old keys still open the old bundle and new keys open nothing.">
      {!file ? <div><button className="btn btn-primary" disabled={!!busy} onClick={() => run("file", async () => setFile(await workspaces.recipients(ws.id)))}>Show the steps</button></div> : (
        <ol className="stack">
          <li><CopyBox label="Save this list of keys on the server" text={file.content} fileName={file.path.split("/").pop()} /></li>
          <li><CopyBox label="Then run this on the server" text={file.apply_with} /><p className="small muted">{file.note}</p></li>
          <li><button className="btn btn-primary" disabled={!!busy} onClick={async () => { if (await run("done", () => workspaces.keysApplied(ws.id), "Marked as done")) reload(); }}>I ran it, it worked</button></li>
        </ol>
      )}
      <Problem text={error} />
    </Panel>
  );
}

function Recovery({ ws, role, members, reload }: TabProps) {
  const p = ws.shamir_policy;
  const most = members.length;
  const [k, setK] = useState(String(p?.k ?? 2));
  const [n, setN] = useState(String(p?.n ?? Math.min(3, most)));
  const { busy, error, run, setError } = useAction();
  async function save(ev: React.FormEvent) {
    ev.preventDefault();
    const [a, b] = [Number(k), Number(n)];
    if (!Number.isInteger(a) || !Number.isInteger(b) || a < 2 || b < a) return setError("At least two pieces must be needed, and not more than there are.");
    if (b > most) return setError(`Everyone keeps at most one piece, and ${most} people are in the group: make at most ${most} pieces.`);
    if (await run("save", () => workspaces.setRecovery(ws.id, a, b), "Recovery rule saved")) reload();
  }
  return (
    <Panel title="Recovery rule" intro="An agreement for the case that admins lose their keys: the recovery secret is split into pieces, and several people must bring theirs together. You split it on your own devices; Agora only writes down the rule.">
      <p>{p ? `Any ${p.k} of ${p.n} pieces together open the recovery secret.` : "No rule yet."}</p>
      {p?.outdated && <p className="alert alert-warning">Someone left the group since. Split the secret again and save the rule.</p>}
      {role === "admin" && most < 2 && <p className="small muted">A rule needs at least two people in the group.</p>}
      {role === "admin" && most >= 2 && (
        <form className="row" aria-label="Recovery rule" onSubmit={save}>
          <label className="field">Pieces needed<input className="ws-amount" type="number" min={2} value={k} onChange={(ev) => setK(ev.target.value)} /></label>
          <label className="field">Pieces in all<input className="ws-amount" type="number" min={2} value={n} onChange={(ev) => setN(ev.target.value)} /></label>
          <button className="btn" disabled={!!busy}>Save the rule</button>
        </form>
      )}
      <Problem text={error} />
    </Panel>
  );
}

function Exports({ ws, me, role, members }: TabProps) {
  const s = useApi(() => workspaces.exports(ws.id), [ws.id]);
  const { busy, error, run } = useAction();
  const act = async (name: string, fn: () => Promise<unknown>, done: string) => { if (await run(name, fn, done)) s.reload(); };
  return (
    <Panel title="A copy of your files" intro="Agora cannot read the server, so a group admin makes the copy there with the command agora-export, locked with your own key.">
      <Async state={s} skeleton="line">{(d) => {
        const waiting = d.requests.some((r) => r.user_id === me && r.status === "requested");
        return (
          <>
            {d.requests.length > 0 && <ul className="ws-list">{d.requests.map((r) => (
              <li key={r.id}><span>{r.user_id === me ? "You" : nameOf(members, r.user_id)}, <When at={r.created_at} /><br />
                <span className="small muted">{r.status === "requested" ? "Waiting for a group admin" : r.status === "done" ? "Done: ask the admin for the file" : "Withdrawn"}</span></span>
                {r.status === "requested" && <span className="row">
                  {role === "admin" && <button className="btn btn-sm" disabled={!!busy} onClick={() => act("done", () => workspaces.exportDone(ws.id, r.id), "Marked as done")}>Mark as done</button>}
                  {r.user_id === me && <button className="btn btn-sm btn-ghost" disabled={!!busy} onClick={() => act("cancel", () => workspaces.exportCancel(ws.id, r.id), "Withdrawn")}>Withdraw</button>}
                </span>}</li>
            ))}</ul>}
            {!waiting && <div><button className="btn" disabled={!!busy} onClick={() => act("ask", () => workspaces.askExport(ws.id), "The admins were asked")}>Ask for a copy of my files</button></div>}
          </>
        );
      }}</Async>
      <Problem text={error} />
    </Panel>
  );
}
