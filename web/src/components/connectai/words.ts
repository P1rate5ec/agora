// Plain words for what a connected AI may do and has done. Members never see raw permission or tool names.
import type { AuditRow, ScopeInfo } from "@/lib/api/byoagent";

/** Permissions that are never ticked for the member: it speaks for them, reveals who they know, or reaches others' AI.
 * The server marks them too. */
const SENSITIVE = new Set(["groups.post", "connections.read", "requests.read", "a2a.handshake"]);
export const isSensitive = (s: ScopeInfo) => s.sensitive === true || SENSITIVE.has(s.scope);

/** One line per thing that happened, in the server's plain words. Per-tool counting rows are not repeated. */
export function activityLines(rows: AuditRow[]): { id: string; text: string; at: string }[] {
  const how: Record<string, string> = { denied: "not allowed", limited: "stopped: too many calls", error: "did not work" };
  return rows.filter((r) => !r.action.startsWith("tool.")).map((r) => {
    const what = r.label || "Used Agora";
    return { id: r.id, text: how[r.outcome] ? `${what} (${how[r.outcome]})` : what, at: r.at };
  });
}

/** How many times this AI used Agora in the last 30 days, from its activity rows. */
export function callsIn30Days(rows: AuditRow[], now = Date.now()): number {
  return rows.filter((r) => r.action === "call" && now - Date.parse(r.at) < 30 * 86_400_000).length;
}
