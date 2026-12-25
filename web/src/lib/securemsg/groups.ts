/**
 * Small groups. Agora keeps who is in a group and lets members reach each other, but this device decides whom it writes
 * to: someone who appears in Agora's list and was not accepted here is "joining", and nothing is sent until the member
 * says yes. People who left simply stop getting messages.
 */
import type { SecureGroup } from "@/lib/api/securemsg";
import { oneLine } from "./base";
import type { Conversation, VaultState } from "./types";
import { contactOf } from "./trust";

export const groupThread = (conv: string) => `g:${conv}`;

/** Bring conversations in line with Agora's list of my groups. Never adds anyone to `members` by itself. */
export function foldGroups(s: VaultState, groups: SecureGroup[]): void {
  const listed = new Map(groups.map((g) => [g.conv, g]));
  for (const g of groups) {
    for (const m of g.members) if (m.user_id !== s.user_id && m.display_name) contactOf(s, m.user_id).name = oneLine(m.display_name) || "Agora member";
    if (g.my_state !== "joined") continue;
    const others = g.members.map((m) => m.user_id).filter((u) => u !== s.user_id);
    const known = s.convs[g.conv];
    if (known && s.conversations[known]?.kind !== "group") continue; // a one-to-one conversation never becomes a group
    // Joined from another device: start with nobody accepted here, so the member sees who is in it first.
    const c = (s.conversations[groupThread(g.conv)] ??= newGroup(g, []));
    s.convs[g.conv] = c.thread;
    c.version = g.version;
    c.owner = g.owner_user_id;
    delete c.left;
    c.members = c.members.filter((u) => others.includes(u));
    const joining = others.filter((u) => !c.members.includes(u));
    if (joining.length) c.joining = joining; else delete c.joining;
  }
  for (const c of Object.values(s.conversations)) {
    if (c.kind === "group" && listed.get(c.conv)?.my_state !== "joined") c.left = true;
  }
}

function newGroup(g: SecureGroup, members: string[]): Conversation {
  return { thread: groupThread(g.conv), conv: g.conv, kind: "group", members, title: null, updated: Date.now(), unread: 0, preview: null, ttl: 0,
    owner: g.owner_user_id, version: g.version };
}
/** I started this group, or accepted the invitation after seeing these people: they are the ones I write to. */
export function openGroup(s: VaultState, g: SecureGroup, accepted: string[], title: string | null): Conversation {
  const c = newGroup(g, accepted.filter((u) => u !== s.user_id));
  if (title) c.title = title;
  s.conversations[c.thread] = c;
  s.convs[g.conv] = c.thread;
  return c;
}
export function acceptJoining(s: VaultState, thread: string, shown: string[]): void {
  const c = s.conversations[thread];
  if (!c?.joining) return;
  c.members = [...new Set([...c.members, ...c.joining.filter((u) => shown.includes(u))])];
  c.joining = c.joining.filter((u) => !shown.includes(u));
  if (!c.joining.length) delete c.joining;
}
