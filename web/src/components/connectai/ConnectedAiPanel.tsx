"use client";
// Group admins: every member's own AI that may use this group, with a way to take it out. Self-contained: it shows
// nothing while the feature is off, and the server answers only admins.
import { useState } from "react";
import { byoagent } from "@/lib/api";
import type { GroupAgent } from "@/lib/api/byoagent";
import { useApi } from "@/lib/useApi";
import { useFeatures } from "@/lib/useFeatures";
import { isEnabled } from "@/lib/release";
import { ConfirmButton } from "@/components/Confirm";
import { AiLabel, Async } from "@/components/ui";
import "@/styles/connectai.css";

const CAN: Record<string, string> = { read: "read", draft: "draft", post: "post" };
const words = (scopes: string[]) => ["read", "draft", "post"].filter((s) => scopes.includes(s)).map((s) => CAN[s]).join(", ");

export function ConnectedAiPanel({ groupId }: { groupId: string }) {
  const features = useFeatures().data;
  return isEnabled(features, "byoagent") ? <Panel groupId={groupId} /> : null;
}

function Panel({ groupId }: { groupId: string }) {
  const list = useApi(() => byoagent.groupAgents(groupId), [groupId]);
  const [error, setError] = useState<string | null>(null);
  async function remove(a: GroupAgent) {
    setError(null);
    try {
      await byoagent.removeGroupAgent(groupId, a.id);
      list.reload();
    } catch (e) {
      setError(`Could not remove ${a.agent_name}: ${e instanceof Error ? e.message : "try again"}`);
    }
  }
  return (
    <section className="stack" aria-label="Members' connected AI">
      <h3>Members&apos; connected AI</h3>
      {error && <p role="alert" className="alert alert-error small">{error}</p>}
      <Async state={list} empty={(d) => d.length === 0}
        emptyState={<p className="small muted">No member has let their own AI into this group.</p>}>
        {(d) => (
          <ul className="connectai-list">
            {d.map((a) => (
              <li key={a.id} className="spread">
                <div>
                  <strong>{a.agent_name}</strong> <AiLabel />
                  <p className="small muted flush">{a.owner_name ? `${a.owner_name}'s AI. ` : ""}It may {words(a.scopes)}.</p>
                </div>
                <ConfirmButton label="Remove" question={`Remove ${a.agent_name} from this group?`} yesLabel="Yes, remove"
                  onConfirm={() => remove(a)} />
              </li>
            ))}
          </ul>
        )}
      </Async>
    </section>
  );
}
