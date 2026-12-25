"use client";
// The AI assistant of one group: whether it is on, what it can read, a box to ask it, and (for admins) the switch.
import Link from "next/link";
import { useState } from "react";
import { agents } from "@/lib/api";
import type { Answer, GroupAssistant } from "@/lib/api/agents";
import type { Group } from "@/lib/api/groups";
import { useQuery } from "@/lib/useApi";
import { AiLabel, Async } from "@/components/ui";
import { SectionHeading, SwitchRow } from "@/components/kit";
import { formatAbsolute } from "@/lib/format";
import { UsageBars } from "./AiSwitches";
import { Outcome, useRun } from "./shared";

/** `consentShown`: the page around it already says whether the member's own messages are read. */
export function GroupAiPanel({ group, consentShown = false }: { group: Group; consentShown?: boolean }) {
  const state = useQuery(["agents", "assistant", group.id, group.ai_policy], () => agents.assistant(group.id));
  return (
    <section className="gsection" aria-labelledby="gai-h">
      <SectionHeading id="gai-h" glyph="proxy">AI assistant</SectionHeading>
      <Async state={state}>{(a) => <Panel a={a} consentShown={consentShown} onChange={(next) => state.setData(next)} />}</Async>
    </section>
  );
}

function Panel({ a, consentShown, onChange }: { a: GroupAssistant; consentShown: boolean; onChange: (a: GroupAssistant) => void }) {
  const { busy, error, done, run } = useRun();
  const humansOnly = a.ai_policy === "humans_only";
  return (
    <div className="stack">
      {a.can_manage && (
        <SwitchRow label="Assistant in this group" checked={a.enabled} disabled={busy || (humansOnly && !a.enabled)}
          hint={humansOnly ? "This group is for humans only. Change the AI setting under Manage group first." : "Members can ask it questions."}
          onChange={(e) => void run(async () => onChange(await agents.setAssistant(a.group_id, e.target.checked)), e.target.checked ? "The assistant is on." : "The assistant is off.")} />
      )}
      {!a.working && a.reason && <p className="small muted flush">{a.reason}</p>}
      <Outcome error={error} done={done} />
      {a.working && (
        <>
          <div className="small">
            <p className="flush"><strong>What it can read:</strong> {a.reads_note}</p>
            {a.replies_note && <p className="flush muted">{a.replies_note}</p>}
            {a.ai_since && <p className="flush muted">AI has been allowed here since {formatAbsolute(a.ai_since)}.</p>}
            {!a.my_ai_opt_in && !consentShown && <p className="flush muted">Your own messages are left out until you turn AI on in <Link href="/agents">My AI</Link>.</p>}
            {a.skills.length > 0 && <p className="flush muted">Added skills: {a.skills.map((s) => s.name).join(", ")}.</p>}
          </div>
          <Ask a={a} />
        </>
      )}
      {a.usage && <details className="small"><summary>How much this group has used</summary><UsageBars usage={a.usage} /></details>}
    </div>
  );
}

const DELIVERED: Record<Answer["delivered"], string> = {
  response: "Only you can see this answer.", posted: "Posted in the group chat, labelled AI.", dm: "Sent to you as a private message.",
  queued: "It will arrive in the chat shortly.", none: "Only you can see this answer.",
};

function Ask({ a }: { a: GroupAssistant }) {
  const [text, setText] = useState("");
  const [post, setPost] = useState(false);
  const [answer, setAnswer] = useState<Answer | null>(null);
  const { busy, error, done, run } = useRun();
  const ask = (q: string) => run(async () => {
    setAnswer(null);
    setAnswer(await agents.ask(a.group_id, { text: q, ...(post && a.replies === "topic" ? { post: true } : {}) }));
  });
  return (
    <form className="stack" onSubmit={(e) => { e.preventDefault(); if (text.trim()) void ask(text.trim()); }}>
      <div className="field">
        <label htmlFor="gai-q">Ask the assistant</label>
        <textarea id="gai-q" rows={2} value={text} maxLength={4000} onChange={(e) => setText(e.target.value)} />
      </div>
      {a.commands.length > 0 && (
        <div className="row">{a.commands.map((c) => <button key={c.command} type="button" className="btn btn-sm btn-ghost" disabled={busy} onClick={() => void ask(c.command)}>{c.label}</button>)}</div>
      )}
      {a.replies === "topic" && <label className="check"><input type="checkbox" checked={post} onChange={(e) => setPost(e.target.checked)} /> Post the answer in the group chat for everyone</label>}
      <div className="row"><button type="submit" className="btn btn-primary" disabled={busy || !text.trim()}>{busy ? "Thinking…" : "Ask"}</button></div>
      <Outcome error={error} done={done} />
      {answer && (
        <div className="stack notice" role="region" aria-label="Answer">
          <p className="flush" style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}><AiLabel /> {answer.answer}</p>
          <p className="small muted flush">{DELIVERED[answer.delivered]} AI can be wrong.</p>
        </div>
      )}
    </form>
  );
}
