"use client";
// Everything an AI wrote that waits for the member: the built-in assistant and connected AI apps in one list. The
// member reads the whole text, sees who it goes to, may edit it, and only then approves or rejects it.
import Link from "next/link";
import { useId, useState } from "react";
import { agents } from "@/lib/api";
import type { Approval } from "@/lib/api/agents";
import { useApi } from "@/lib/useApi";
import { formatAbsolute } from "@/lib/format";
import { AiLabel, Async, StatusTag } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { EmptyState, TabPanel, Tabs } from "@/components/kit";

const STATUS_WORDS: Record<Approval["status"], string> = { pending: "Waiting for you", approved: "Approved", rejected: "Rejected", expired: "Expired" };

const errorText = (e: unknown) => (e instanceof Error && e.message ? e.message : "That did not work. Try again.");

/** Where an approved draft goes, in words. */
function destination(a: Approval): string {
  const t = a.target;
  if (!t) return a.action === "home_post" ? "Your Home feed" : "";
  if (t.kind === "person") return t.name;
  return t.topic ? `${t.name}, topic “${t.topic}”` : t.name;
}

/** The question before approving, naming what will happen. */
function question(a: Approval): string {
  const to = destination(a);
  return to ? `${a.action_label} under your name: ${to}. Go ahead?` : `${a.action_label} under your name. Go ahead?`;
}

export function Approvals() {
  const [tab, setTab] = useState<"pending" | "history">("pending");
  const list = useApi(() => agents.approvals(tab), [tab]);
  const [result, setResult] = useState("");
  return (
    <>
      <p role="status" className={result ? "notice" : "sr-only"}>{result}</p>
      <Tabs base="appr" label="Drafts" value={tab} onChange={(v) => { setResult(""); setTab(v as "pending" | "history"); }}
        items={[{ id: "pending", label: "Waiting for you" }, { id: "history", label: "Decided" }]} />
      <TabPanel base="appr" id={tab} className="stack">
        <Async state={list} empty={(d) => d.length === 0}
          emptyState={tab === "pending"
            ? <EmptyState glyph="proxy" title="Nothing is waiting" text="When an AI writes a draft for you, it appears here. Nothing is sent without you." />
            : <EmptyState glyph="done" title="Nothing decided yet" text="Drafts you approve or reject are listed here." />}>
          {(items) => (
            <ul className="plain stack">
              {items.map((a) => <ApprovalCard key={a.id} item={a} onDone={(msg) => { setResult(msg); list.reload(); }} onStale={list.reload} />)}
            </ul>
          )}
        </Async>
      </TabPanel>
    </>
  );
}

function ApprovalCard({ item: a, onDone, onStale }: { item: Approval; onDone: (msg: string) => void; onStale: () => void }) {
  const id = useId();
  const [text, setText] = useState(a.text ?? "");
  const [error, setError] = useState<string | null>(null);
  const pending = a.status === "pending";
  const editable = pending && a.editable && a.text !== null;
  const edited = editable && text !== a.text;
  const to = destination(a);
  async function decide(approve: boolean) {
    setError(null);
    try {
      if (approve) await agents.approve(a, edited ? text : undefined);
      else await agents.reject(a);
      onDone(approve ? `Done: ${a.action_label.toLowerCase()}${to ? ` (${to})` : ""}.` : "Rejected. Nothing was sent.");
    } catch (e) {
      // The draft stays; a reload shows why if it can no longer be sent.
      setError(errorText(e));
      onStale();
    }
  }
  return (
    <li className="card stack" aria-labelledby={`${id}-h`}>
      <div className="spread">
        <h2 id={`${id}-h`} className="flush">{a.action_label}</h2>
        {!pending && <StatusTag status={a.status} label={STATUS_WORDS[a.status]} />}
      </div>
      <p className="small flush"><AiLabel /> Written by {a.agent.name}{a.agent.is_external ? " (an AI app you connected)" : " (your Agora assistant)"}</p>
      {to && <p className="small flush"><strong>Goes to:</strong> {to}</p>}
      {a.context && <p className="small flush"><strong>About:</strong> <Link href={a.context.url.startsWith("/") && !a.context.url.startsWith("//") ? a.context.url : "/questions"}>{a.context.title}</Link></p>}
      {a.text === null ? <p className="small muted flush">There is no text: approving does the action above.</p>
        : editable ? (
          <div className="field">
            <label htmlFor={`${id}-t`}>Draft (you can change it)</label>
            <textarea id={`${id}-t`} value={text} rows={Math.min(16, Math.max(4, Math.ceil(text.length / 48)))} maxLength={8000} onChange={(e) => setText(e.target.value)} />
          </div>
        ) : <p className="note-body flush" style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{a.text}</p>}
      <p className="small muted flush">
        Drafted {formatAbsolute(a.created_at)}
        {pending && a.expires_at ? `. Expires ${formatAbsolute(a.expires_at)}` : ""}
      </p>
      {a.fail_reason && <p className="alert alert-warning flush">{a.fail_reason}</p>}
      {error && <p role="alert" className="alert alert-error flush">{error}</p>}
      {pending && (
        <div className="row">
          <ConfirmButton className="btn-primary" danger={false} label={edited ? "Approve my version" : "Approve"} question={question(a)}
            yesLabel="Yes, approve" disabled={!!a.fail_reason || (editable && !text.trim())} onConfirm={() => decide(true)} />
          <ConfirmButton label="Reject" question="Throw this draft away?" yesLabel="Reject it" onConfirm={() => decide(false)} />
          {edited && <button type="button" className="btn btn-sm btn-ghost" onClick={() => setText(a.text ?? "")}>Undo my changes</button>}
        </div>
      )}
    </li>
  );
}
