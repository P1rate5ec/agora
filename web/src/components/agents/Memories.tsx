"use client";
// What group assistants remember of my own questions, so a follow-up makes sense. The member can read and clear all of it.
import { agents } from "@/lib/api";
import type { Memory } from "@/lib/api/agents";
import { formatDate } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { ConfirmButton } from "@/components/Confirm";
import { Async, timeAgo } from "@/components/ui";
import { Card, Outcome, useRun } from "./shared";

export function Memories() {
  const list = useApi(() => agents.memory());
  const { error, done, run } = useRun();
  const clear = async (what: () => Promise<unknown>, said: string) => { if (await run(what, said)) list.reload(); };
  return (
    <Card title="What assistants remember" note="Your own questions to group assistants and their answers, kept so they can follow up. Only you can see this. It is deleted 90 days after your last question in that group, or when you turn AI off.">
      <Outcome error={error} done={done} />
      <Async state={list} empty={(d) => d.length === 0} emptyState={<p className="small muted flush">Nothing. No assistant remembers anything about you.</p>}>
        {(d) => (
          <>
            <ul className="stack plain" aria-label="What assistants remember">
              {d.map((m) => <Item key={m.id} m={m} onClear={() => clear(() => agents.forget(m.id), "Cleared.")} />)}
            </ul>
            {d.length > 1 && (
              <div><ConfirmButton label="Clear everything" question="Clear everything assistants remember about you? This cannot be undone." yesLabel="Yes, clear everything"
                onConfirm={() => clear(agents.forgetAll, "Cleared. Assistants start fresh with you.")} /></div>
            )}
          </>
        )}
      </Async>
    </Card>
  );
}

function Item({ m, onClear }: { m: Memory; onClear: () => Promise<void> }) {
  const where = m.group_name ?? "A group you left";
  return (
    <li className="stack">
      <p className="flush"><strong>{where}</strong> <span className="small muted">{m.private ? "asked privately" : "asked in the group"}, {timeAgo(m.updated_at)}. Kept until {formatDate(m.kept_until)}.</span></p>
      <details>
        <summary className="small">Read it</summary>
        <div className="stack">
          {m.earlier && <p className="small flush"><span className="muted">Summary of earlier questions: </span>{m.earlier}</p>}
          {m.turns.map((t, i) => <p key={i} className="small flush"><strong>{t.who === "you" ? "You" : "Assistant"}:</strong> {t.text}</p>)}
        </div>
      </details>
      <div><ConfirmButton label="Clear" question={`Clear what the assistant remembers from ${where}?`} yesLabel="Yes, clear" onConfirm={onClear} /></div>
    </li>
  );
}
