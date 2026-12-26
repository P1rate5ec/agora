"use client";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { settleit, type Dispute } from "@/lib/api/settleit";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState } from "@/components/ui";
import { PeoplePicker } from "./PeoplePicker";
import { CLOSED, STATUS_LABEL, TurnBadge, useAction } from "./parts";

export function StartForm() {
  const router = useRouter();
  const [other, setOther] = useState("");
  const [topic, setTopic] = useState("");
  const { run, busy, problem } = useAction(() => {});
  async function submit(e: FormEvent) {
    e.preventDefault();
    await run(async () => {
      const d = await settleit.create(other, topic.trim());
      router.push(`/settle-it/${encodeURIComponent(d.id)}`);
    });
  }
  return (
    <form className="card stack" onSubmit={(e) => void submit(e)} aria-label="Start a disagreement">
      <h2>Settle a disagreement</h2>
      <p className="muted">You each write what you think and what would change your mind, agree one test before anyone sees the result, then record what happened.</p>
      <div className="field"><label htmlFor="si-who">With</label><PeoplePicker id="si-who" value={other} onChange={setOther} /></div>
      <div className="field">
        <label htmlFor="si-topic">What do you disagree about?</label>
        <textarea id="si-topic" rows={2} maxLength={300} value={topic} onChange={(e) => setTopic(e.target.value)} required
          placeholder="Example: the higher temperature changes the yield" />
      </div>
      {problem}
      <div><button type="submit" className="btn btn-primary" disabled={busy || !other || topic.trim().length < 3}>{busy ? "Sending…" : "Send invitation"}</button></div>
    </form>
  );
}

export function DisputeRow({ d }: { d: Dispute }) {
  const who = d.you === "runner" ? `${d.names.A} and ${d.names.B}` : `With ${d.you === "A" ? d.names.B : d.names.A}`;
  return (
    <li className="card stack">
      <div className="spread"><Link href={`/settle-it/${encodeURIComponent(d.id)}`}><strong>{d.topic}</strong></Link>{!CLOSED.includes(d.status) && <TurnBadge d={d} />}</div>
      <span className="small muted">{who}{d.you === "runner" ? " · you run the test" : ""} · {d.status === "invited" && d.you === "B" ? "Invited you" : STATUS_LABEL[d.status]}</span>
    </li>
  );
}

export function SettleList() {
  const [limit, setLimit] = useState(20);
  const state = useApi(() => settleit.list(0, limit), [limit]);
  return (
    <div className="stack">
      <StartForm />
      <section aria-labelledby="si-list" className="stack">
        <h2 id="si-list">Your disagreements</h2>
        <Async state={state} empty={(rows) => !rows.length} emptyState={<EmptyState k="decide" text="Nothing to settle yet." />}>
          {(rows) => (
            <>
              <ul className="stack" style={{ listStyle: "none", padding: 0 }}>
                {[...rows].sort((a, b) => Number(b.turn === "you") - Number(a.turn === "you")).map((d) => <DisputeRow key={d.id} d={d} />)}
              </ul>
              {rows.length === limit && limit < 100 && <button type="button" className="btn" onClick={() => setLimit(limit + 20)}>Show more</button>}
            </>
          )}
        </Async>
      </section>
    </div>
  );
}
