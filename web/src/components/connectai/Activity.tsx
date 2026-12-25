"use client";
import { byoagent } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { Async, timeAgo } from "@/components/ui";
import { activityLines, callsIn30Days } from "./words";

/** What one AI did, newest first, in plain words. */
export function Activity({ agentId }: { agentId: string }) {
  const rows = useApi(() => byoagent.activity(agentId), [agentId]);
  return (
    <Async state={rows} empty={(d) => activityLines(d).length === 0}
      emptyState={<p className="small muted">Nothing yet.</p>}>
      {(d) => (
        <>
          <p className="small">{callsIn30Days(d)} {callsIn30Days(d) === 1 ? "use" : "uses"} of Agora in the last 30 days.</p>
          <ul className="connectai-log small">
            {activityLines(d).slice(0, 50).map((l) => (
              <li key={l.id}><span>{l.text}</span> <time dateTime={l.at} className="muted">{timeAgo(l.at)}</time></li>
            ))}
          </ul>
        </>
      )}
    </Async>
  );
}
