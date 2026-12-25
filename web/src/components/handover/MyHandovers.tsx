"use client";
import Link from "next/link";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { groups } from "@/lib/api";
import { handover, type HandoverSummary } from "@/lib/api/handover";
import { useApi } from "@/lib/useApi";
import { Select, Skeleton, ErrorState, EmptyState } from "@/components/kit";
import { DIVIDED, PLAIN_LIST, Problem, useAction } from "./common";

export function statusLine(h: Pick<HandoverSummary, "status" | "progress" | "filed">): string {
  if (h.status === "declined") return "Discarded";
  if (h.filed) return "Filed with the group";
  if (h.status === "review") return "Draft ready for you to check";
  return `${h.progress.answered} of ${h.progress.total} questions answered`;
}

function StartForm({ onStarted }: { onStarted: () => void }) {
  const router = useRouter();
  const mine = useApi(() => groups.mine(), []);
  const [gid, setGid] = useState("");
  const [who, setWho] = useState("");
  const [asked, setAsked] = useState<string | null>(null);
  const { busy, error, run } = useAction();
  const group = mine.data?.find((g) => g.id === gid);
  const admin = group?.my_role === "admin";
  const members = useApi(() => (admin ? groups.members(gid) : Promise.resolve([])), [gid, admin]);
  const people = (members.data ?? []).filter((m) => m.role !== "admin" && !(m as { is_agent?: boolean }).is_agent);
  return (
    <form className="stack" aria-label="Start a handover" onSubmit={(e) => {
      e.preventDefault();
      setAsked(null);
      void run(async () => {
        if (who && admin) {
          const r = await handover.ask(gid, who);
          setAsked(r.person);
          setWho("");
        } else {
          const h = await handover.start(gid);
          onStarted();
          router.push(`/unfinished-business/interviews/${h.id}`);
        }
      });
    }}>
      <div className="field" style={{ maxWidth: 360 }}>
        <label htmlFor="ho-group">Group</label>
        <Select id="ho-group" value={gid} onChange={(v) => { setGid(v); setWho(""); setAsked(null); }}
          options={[{ value: "", label: mine.loading ? "Loading…" : "Choose a group" }, ...(mine.data ?? []).map((g) => ({ value: g.id, label: g.name }))]} />
      </div>
      {admin && people.length > 0 && (
        <div className="field" style={{ maxWidth: 360 }}>
          <label htmlFor="ho-who">Who is writing it</label>
          <Select id="ho-who" value={who} onChange={setWho}
            options={[{ value: "", label: "Me" }, ...people.map((m) => ({ value: m.user_id, label: m.display_name ?? "Member" }))]} />
        </div>
      )}
      {mine.error && <Problem text={mine.error} />}
      <Problem text={error} />
      {asked && <p role="status" className="small">Asked {asked}. Their answers stay private until they file the document.</p>}
      <div><button type="submit" className="btn btn-primary" disabled={!gid || busy}>{who ? "Ask for a handover" : "Start my handover"}</button></div>
    </form>
  );
}

export function MyHandovers() {
  const state = useApi(() => handover.mine(), []);
  return (
    <div className="stack">
      <section className="card stack" aria-label="Start a handover">
        <h2>Start a handover</h2>
        <p className="small muted">A few questions, one at a time. You can stop and come back. Nothing is shared until you file the document.</p>
        <StartForm onStarted={state.reload} />
      </section>
      <section className="card" aria-label="My handovers">
        <h2>My handovers</h2>
        {state.error ? <ErrorState message={state.error} onRetry={state.reload} />
          : state.loading || !state.data ? <Skeleton variant="row" count={2} label="Loading handovers" />
          : state.data.length === 0 ? <EmptyState compact text="You have no handovers." />
          : (
            <ul className="stack" style={PLAIN_LIST}>
              {state.data.map((h, i) => (
                <li key={h.id} className="spread" style={DIVIDED(i)}>
                  <div>
                    <strong>{h.group_name}</strong>
                    <div className="small muted">{statusLine(h)}</div>
                  </div>
                  <Link className="btn btn-sm" href={`/unfinished-business/interviews/${h.id}`} aria-label={`Open the handover for ${h.group_name}`}>Open</Link>
                </li>
              ))}
            </ul>
          )}
      </section>
    </div>
  );
}
