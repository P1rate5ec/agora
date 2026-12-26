"use client";
import Link from "next/link";
import { useState } from "react";
import { passport, type MyAgent, type Overview, type OwnerDisplay } from "@/lib/api/passport";
import { useApi, type ApiState } from "@/lib/useApi";
import { Async, EmptyState } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { CardTitle, toast } from "@/components/kit";
import { AllowanceEditor, AllowanceSummary } from "./AllowanceEditor";
import { PassportFacts, Problem, useAction } from "./parts";
import { Payments } from "./Payments";

type Panel = "passport" | "allowance" | "payments";
const PANELS: [Panel, string][] = [["passport", "Passport"], ["allowance", "Allowance"], ["payments", "Payments"]];

export function MyAgents({ state, onApprovals }: { state: ApiState<Overview>; onApprovals: () => void }) {
  return (
    <Async state={state}>
      {(o) => !o.agents.length ? (
        <EmptyState k="proxy" title="You have no AI agents" text="Connect an AI to Agora first. It gets a passport by itself."
          actions={[{ label: "Connect your AI", href: "/connect-ai" }]} />
      ) : (
        <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }} aria-label="My agents">
          {o.agents.map((a) => <AgentCard key={a.agent_id} agent={a} penName={o.pen_name} reload={state.reload} onApprovals={onApprovals} />)}
        </ul>
      )}
    </Async>
  );
}

function stateLine(a: MyAgent): string {
  if (a.passport_state === "withdrawn") return "Passport withdrawn: nobody can open it.";
  if (a.passport_state === "stopped") return "This agent is stopped. Its passport says so to anyone who opens it.";
  return "Passport is public: anyone with the link can open it.";
}

function AgentCard({ agent, penName, reload, onApprovals }: { agent: MyAgent; penName: string | null; reload: () => void; onApprovals: () => void }) {
  const [open, setOpen] = useState<Panel | null>(null);
  const working = agent.status === "active";
  const panel = `ag-${agent.agent_id}-panel`;
  return (
    <li className="card stack">
      <div className="spread">
        <CardTitle as="h2">{agent.name}</CardTitle>
        <span className="row"><span className="tag tag-ai">AI</span><span className="tag">{working ? "Working" : "Stopped"}</span></span>
      </div>
      <p className="small muted">{agent.kind === "outside" ? "An outside AI you connected" : "Your Agora assistant"}. {stateLine(agent)}</p>
      {working && <AllowanceSummary a={agent.allowance} />}
      {working && agent.approvals_waiting > 0 && (
        <p><button type="button" className="btn btn-sm btn-primary" onClick={onApprovals}>
          {agent.approvals_waiting} {agent.approvals_waiting === 1 ? "payment is" : "payments are"} waiting for you</button></p>
      )}
      <div className="row" role="group" aria-label={`Open for ${agent.name}`}>
        {PANELS.filter(([k]) => working || k !== "allowance").map(([k, label]) => (
          <button key={k} type="button" className="btn btn-sm" aria-expanded={open === k} aria-controls={panel} onClick={() => setOpen(open === k ? null : k)}>{label}</button>
        ))}
      </div>
      <div id={panel} hidden={!open}>
        {open === "passport" && <PassportPanel agent={agent} penName={penName} reload={reload} />}
        {open === "allowance" && <AllowanceEditor agent={agent} onSaved={() => { setOpen(null); reload(); }} />}
        {open === "payments" && <Payments agent={agent} onChanged={reload} />}
      </div>
    </li>
  );
}

function PassportPanel({ agent, penName, reload }: { agent: MyAgent; penName: string | null; reload: () => void }) {
  const preview = useApi(() => passport.preview(agent.agent_id), [agent.agent_id]);
  const act = useAction();
  const id = `pp-${agent.agent_id}`;
  async function change(fn: () => Promise<unknown>, done: string) {
    if (await act.run(fn)) { toast(done); preview.reload(); reload(); }
  }
  async function copyLink() {
    if (await act.run(() => navigator.clipboard.writeText(agent.share_url).catch(() => {
      throw new Error("Could not copy. Select the link below and copy it yourself.");
    }))) toast("Link copied");
  }
  async function download() {
    await act.run(async () => {
      const doc = await passport.get(agent.agent_id);
      const url = URL.createObjectURL(new Blob([JSON.stringify(doc, null, 2)], { type: "application/json" }));
      const link = document.createElement("a");
      link.href = url;
      link.download = "agent-passport.json";
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
  }
  const names: [OwnerDisplay, string][] = [["name", "My name"], ["pen_name", penName ? `My pen name (${penName})` : "My pen name"]];
  return (
    <div className="stack">
      <Problem text={act.error} />
      {agent.passport_state !== "withdrawn" && (
        <div className="stack">
          <div className="row">
            <button type="button" className="btn btn-sm btn-primary" disabled={act.busy} onClick={copyLink}>Copy link</button>
            <button type="button" className="btn btn-sm" disabled={act.busy} onClick={download}>Save a signed copy</button>
          </div>
          <p className="small muted" style={{ overflowWrap: "anywhere" }}>The link always shows the current passport: <a href={agent.share_url} target="_blank" rel="noopener noreferrer">{agent.share_url}</a>. A signed copy is a file that counts for 24 hours.</p>
        </div>
      )}
      <fieldset disabled={act.busy}><legend>Name shown as its owner</legend>
        {names.map(([v, label]) => (
          <label key={v} className="check" style={{ paddingBlock: 8 }}><input type="radio" name={`${id}-owner`} checked={agent.owner_display === v} disabled={v === "pen_name" && !penName}
            onChange={() => change(() => passport.setOwnerDisplay(agent.agent_id, v), "Saved. Copies made before no longer count.")} /> {label}</label>
        ))}
        <p className="small muted">{penName ? "Someone who saw your name before may remember it. Older signed copies stop counting when you change this."
          : <>You have no pen name yet. You can <Link href="/profile/edit">add one to your profile</Link>.</>}</p>
      </fieldset>
      <section className="feature-sub stack" aria-label="What others see" style={{ border: "1px solid var(--line-1)", borderRadius: "var(--radius-card)", padding: "var(--space-4)" }}>
        <p className="small muted">{agent.passport_state === "withdrawn" ? "This is what others would see if you share it again:" : "This is what others see:"}</p>
        <Async state={preview}>
          {(p) => (
            <>
              <PassportFacts doc={p.passport} can={p.can} />
              {p.groups.length > 0 && <p className="small">Only you see which groups: {p.groups.map((g) => g.name).join(", ")}.</p>}
            </>
          )}
        </Async>
      </section>
      <div>
        {agent.passport_state === "withdrawn"
          ? agent.status === "active" && <button type="button" className="btn btn-sm btn-primary" disabled={act.busy} onClick={() => change(() => passport.share(agent.agent_id), "Passport is public again")}>Share it again</button>
          : <ConfirmButton label="Withdraw passport" yesLabel="Withdraw it" question="The link stops working and every copy people kept stops counting. The agent keeps working. You can share it again later."
              onConfirm={() => change(() => passport.withdraw(agent.agent_id), "Passport withdrawn")} />}
      </div>
    </div>
  );
}
