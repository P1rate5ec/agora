"use client";
import { useId, useState } from "react";
import { workspaces, type FileToApply } from "./api";
import { RulePicker } from "./CreateSteps";
import { CopyBox, Panel, Problem, useAction, type TabProps } from "./Parts";
import { Votes } from "./Votes";
import { RULES } from "./words";

export function ToolsTab(p: TabProps) {
  const { ws } = p;
  const i = ws.installs;
  return (
    <div className="stack">
      <Panel title="Apps and tools" intro="Chosen when the workspace was made. To add more later, an admin runs agora-install on the server.">
        <p>Apps: <strong>{ws.template_label}</strong></p>
        {i?.bundles?.length ? <p>Tool bundles: <strong>{i.bundles.join(", ")}</strong>{i.tools?.length ? `, plus ${i.tools.join(", ")}` : ""}</p> : <p className="muted">No tool bundles were chosen.</p>}
        {i?.tiers?.includes("paid") && <p className="small muted">Paid tools need your group&rsquo;s own licence or subscription. Agora does not sell or bill them.</p>}
      </Panel>
      <Firewall {...p} />
      <UploadRules {...p} />
    </div>
  );
}

function Firewall({ ws, role, reload }: TabProps) {
  const id = useId();
  const f = ws.agent_firewall;
  const [reason, setReason] = useState("");
  const { busy, error, run, setError } = useAction();
  async function change() {
    if (f.on && f.default && !reason.trim()) return setError("Say why it is switched off.");
    if (await run("fw", () => workspaces.setFirewall(ws.id, !f.on, reason.trim()), "Saved. Now apply it on the server")) { setReason(""); reload(); }
  }
  return (
    <Panel title="Agent firewall">
      <p>It is <strong>{f.on ? "on" : "off"}</strong> for this workspace.{!f.on && f.reason ? ` Reason: "${f.reason}"` : ""}</p>
      <p className="small muted">{f.note}</p>
      {role === "admin" && f.available && (
        <>
          <CopyBox label="To apply the setting, run this on the server" text={f.apply_with} />
          {f.on && f.default && <div className="field"><label htmlFor={`${id}-r`}>Why switch it off?</label><input id={`${id}-r`} value={reason} maxLength={300} onChange={(ev) => setReason(ev.target.value)} aria-describedby={`${id}-h`} />
            <span id={`${id}-h`} className="hint">The group can read this in the history.</span></div>}
          <div><button className={f.on ? "btn btn-danger" : "btn"} disabled={!!busy} onClick={change}>{f.on ? "Switch it off" : "Switch it on"}</button></div>
        </>
      )}
      <Problem text={error} />
    </Panel>
  );
}

function UploadRules({ ws, reload }: TabProps) {
  const [draft, setDraft] = useState<string[] | null>(null);
  const [file, setFile] = useState<FileToApply | null>(null);
  const [voting, setVoting] = useState(0);
  const { busy, error, run } = useAction();
  const same = draft && [...draft].sort().join() === [...ws.upload_rules].sort().join();
  return (
    <Panel title="Rules for new files" intro="What the server does with files people add. It happens on your server; Agora scans nothing.">
      {ws.upload_rules.length ? <ul>{ws.upload_rules.map((r) => <li key={r}>{RULES[r]?.label ?? r}</li>)}</ul> : <p className="muted">No rules: files are kept as they are.</p>}
      {voting > 0 && <p role="status" className="alert alert-info">The group votes on the new rules. They count once the vote passes.</p>}
      <Votes ws={ws} about="workspaces.set_upload_rules" stamp={voting} onVoted={reload} />
      {draft ? (
        <>
          <RulePicker value={draft} onChange={setDraft} />
          <div className="row">
            <button className="btn btn-primary" disabled={!!busy || !!same} onClick={() => run("rules", async () => {
              const r = await workspaces.setRules(ws.id, draft);
              setVoting((n) => (r.status === "proposed" ? n + 1 : 0)); setDraft(null); setFile(null); reload();
            })}>Suggest these rules</button>
            <button className="btn btn-ghost" onClick={() => setDraft(null)}>Cancel</button>
          </div>
        </>
      ) : (
        <div className="row">
          <button className="btn" onClick={() => setDraft(ws.upload_rules)}>Change the rules</button>
          <button className="btn" disabled={!!busy} onClick={() => run("file", async () => setFile(await workspaces.rulesFile(ws.id)))}>How to apply them on the server</button>
        </div>
      )}
      {file && <><CopyBox label="Save this file on the server" text={file.content} fileName={file.path.split("/").pop()} /><CopyBox label="Then run this in the same folder" text={file.apply_with} /></>}
      <Problem text={error} />
    </Panel>
  );
}
