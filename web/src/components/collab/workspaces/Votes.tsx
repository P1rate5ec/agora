"use client";
// The group's open votes about this workspace, so nobody has to look for them on another page.
import { http } from "@/lib/api/http";
import { useApi } from "@/lib/useApi";
import { formatDay } from "@/lib/format";
import { Problem, useAction } from "./Parts";
import type { Workspace } from "./api";
import { RULES } from "./words";

interface Proposal {
  id: string; action: string; title: string; status: string; closes_at: string; my_vote: string | null;
  payload: { workspace_id?: string; rules?: string[] };
}
export type VoteAbout = "workspaces.end" | "workspaces.set_upload_rules";
const SAID: Record<string, string> = { yes: "yes", no: "no", abstain: "no opinion" };

export const votes = {
  open: async (ws: Workspace, about: VoteAbout) =>
    (await http.get<Proposal[]>(`/governance/groups/${encodeURIComponent(ws.group_id)}/proposals`))
      .filter((p) => p.status === "open" && p.action === about && p.payload.workspace_id === ws.id && (about !== "workspaces.end" || p.id === ws.end?.proposal_id)),
  cast: (id: string, choice: string) => http.post<unknown>(`/governance/proposals/${encodeURIComponent(id)}/vote`, { choice }),
};

/** `stamp` changes when a new vote may have been opened. */
export function Votes({ ws, about, stamp, onVoted }: { ws: Workspace; about: VoteAbout; stamp?: unknown; onVoted: () => void }) {
  const list = useApi(() => votes.open(ws, about), [ws.id, ws.end?.proposal_id, about, stamp]);
  const { busy, error, run } = useAction();
  async function cast(id: string, choice: string) {
    if (await run("vote", () => votes.cast(id, choice), "Your vote counts")) { list.reload(); onVoted(); }
  }
  if (list.error) return <Problem text="The open votes could not be loaded. Reload the page to try again." />;
  if (!list.data?.length) return null;
  return (
    <ul className="ws-list" aria-label="Open votes">
      {list.data.map((p) => {
        const what = about === "workspaces.end" ? p.title : `New rules: ${(p.payload.rules ?? []).map((r) => RULES[r]?.label ?? r).join("; ") || "none"}`;
        return (
          <li key={p.id}>
            <p><strong>{what}</strong><br /><span className="small muted">Open until {formatDay(p.closes_at)}, or until everyone has voted.{p.my_vote ? ` You voted ${SAID[p.my_vote] ?? p.my_vote}.` : ""}</span></p>
            {!p.my_vote && (
              <div className="row" role="group" aria-label={`Your vote: ${what}`}>
                <button type="button" className="btn btn-primary" disabled={!!busy} onClick={() => void cast(p.id, "yes")}>Vote yes</button>
                <button type="button" className="btn" disabled={!!busy} onClick={() => void cast(p.id, "no")}>Vote no</button>
                <button type="button" className="btn btn-ghost" disabled={!!busy} onClick={() => void cast(p.id, "abstain")}>No opinion</button>
              </div>
            )}
          </li>
        );
      })}
      {error && <li><Problem text={error} /></li>}
    </ul>
  );
}
