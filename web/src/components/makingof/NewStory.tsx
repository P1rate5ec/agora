"use client";
import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { account, groups } from "@/lib/api";
import { makingof } from "@/lib/api/makingof";
import { useApi } from "@/lib/useApi";
import { Select } from "@/components/kit/Select";
import { useAction } from "@/components/story/useAction";
import { ActionStatus } from "@/components/story/ActionStatus";
import { PrivateEvidence } from "./PrivateEvidence";

/** Pick a group (and a paper, if there is one) and draft. */
export function NewStory() {
  const router = useRouter();
  const mine = useApi(() => groups.mine(), []);
  const me = useApi(() => account.me(), []);
  const [groupId, setGroupId] = useState("");
  const [paper, setPaper] = useState("");
  const papers = useApi(() => (groupId ? makingof.papers(groupId) : Promise.resolve([])), [groupId]);
  const action = useAction();

  if (mine.data && mine.data.length === 0) {
    return <p className="notice">A story is told by a group. <Link href="/chats">Join or create a group</Link> first.</p>;
  }
  return (
    <section className="card stack" aria-labelledby="mo-new">
      <h2 id="mo-new">Start a story</h2>
      {mine.error && <p role="alert" className="alert alert-error">Could not load your groups: {mine.error}</p>}
      <div className="field" style={{ maxWidth: 420 }}>
        <label htmlFor="mo-group">Group</label>
        <Select id="mo-group" value={groupId} onChange={(v) => { setGroupId(v); setPaper(""); }}
          options={[{ value: "", label: mine.loading ? "Loading…" : "Choose a group" }, ...(mine.data ?? []).map((g) => ({ value: g.id, label: g.name }))]} />
      </div>
      {groupId && (papers.data?.length ?? 0) > 0 && (
        <div className="field" style={{ maxWidth: 420 }}>
          <label htmlFor="mo-paper">Paper (optional)</label>
          <Select id="mo-paper" value={paper} onChange={setPaper}
            options={[{ value: "", label: "The group's work in general" }, ...papers.data!.map((p) => ({ value: p.id, label: p.title }))]} />
        </div>
      )}
      <p className="small muted">The draft uses only what your group already recorded on Agora. Nothing is posted until everyone named in it has approved the exact words.</p>
      <ActionStatus error={action.error} done={action.done} />
      <div>
        <button type="button" className="btn btn-primary" disabled={!groupId || action.busy}
          onClick={() => action.run(async () => {
            const s = await makingof.create(groupId, paper || undefined);
            router.push(`/making-of/${encodeURIComponent(s.id)}`);
          }, "Draft ready.")}>
          {action.busy ? "Drafting…" : "Draft the story"}
        </button>
      </div>
      {groupId && me.data && <PrivateEvidence key={groupId} groupId={groupId} myId={me.data.user_id} />}
    </section>
  );
}
