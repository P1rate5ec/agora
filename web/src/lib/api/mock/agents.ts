/** Mock of /v1/agents and the approvals list of /v1/byoagent. State resets with resetAgents(). */
import type { Activity, AiSettings, Approval, Brief, GroupAssistant, Memory, PlainUsage, Prescreen, Room, RoomInvite } from "../agents";
import type { MockHit } from "./bots";

type Obj = Record<string, unknown>;
const at = (hours: number) => new Date(Date.now() + hours * 3600_000).toISOString();

const draft = (over: Partial<Approval> & Pick<Approval, "id">): Approval => ({
  action: "post", action_label: "Post in a group", status: "pending", text: "", editable: true, target: null,
  agent: { name: "Ada's assistant", is_external: false }, created_at: at(-2), expires_at: at(160), fail_reason: null, ...over,
});

const usage = (): PlainUsage => ({ text: "You have used a small part of today's AI allowance.", today_percent: 4, month_percent: 1, today_requests: 3, resets_at: at(9), exhausted: false });

interface State {
  settings: AiSettings;
  personal: { id: string; name: string } | null;
  approvals: Approval[];
  outside: Approval[];
  briefs: Brief[];
  prescreens: Prescreen[];
  rooms: Room[];
  invites: RoomInvite[];
  assistants: Record<string, boolean>;
  activity: Activity[];
  memory: Memory[];
  notice: string | null;
}

function seed(): State {
  return {
    settings: {
      ai_opt_in: false, allow_prescreen: false, allow_rooms: false, tiers: {}, shared_fields: ["display_name", "fields", "topics", "open_questions"],
      tier_choices: [{ key: "brief", label: "Catch-up briefs", tier: "standard" }, { key: "draft", label: "Drafts", tier: "standard" }],
    },
    personal: null,
    approvals: [draft({ id: "ap_1", text: "Weekly reading list: two papers on hierarchical models.", target: { kind: "group", id: "g_bayes", name: "Bayesian Methods Reading Group", topic: "reading" } })],
    outside: [draft({ id: "ap_2", action: "connect_request", action_label: "Send a connect request", text: "I enjoyed your work on extreme values. Could we talk?",
      target: { kind: "person", id: "u_kwame", name: "Kwame Mensah" }, agent: { name: "Claude", is_external: true }, created_at: at(-5) })],
    briefs: [], prescreens: [], rooms: [], invites: [{
      group_id: "room_lin", name: "Priors for sparse counts", question: "Which priors work for zero-inflated counts?", invited_by: "Lin Haoran",
      agent_name: "Ada's assistant", max_rounds: 3, invited_at: at(-20), shares: ["research fields", "topics"],
    }],
    assistants: { g_bayes: true },
    activity: [{ action: "approval.created", action_label: "Drafted something for you", agent_name: "Ada's assistant", group_name: "Bayesian Methods Reading Group", at: at(-2) }],
    notice: null,
    memory: [
      { id: "mem_1", group_name: "Bayesian Methods Reading Group", private: false, earlier: null, updated_at: at(-3), kept_until: at(24 * 89),
        turns: [{ who: "you", text: "Which prior did we settle on?" }, { who: "assistant", text: "A half-normal on the scale." }] },
      { id: "mem_2", group_name: "Sparse Counts Lab", private: true, earlier: "You asked about zero-inflated models before.", updated_at: at(-50), kept_until: at(24 * 87), turns: [] },
    ],
  };
}
let s = seed();
let n = 0;
export function resetAgents(): void {
  s = seed();
  n = 0;
}
/** Tests and demos: change the mock's state. */
export function mockAi(): State {
  return s;
}

const ok = (out: unknown): MockHit => ({ hit: true, out });
const fail = (status: number, error: string): MockHit => ({ hit: true, status, error });
const needsAi = () => fail(403, "Turn AI on in My AI first.");

const PEOPLE = [{ user_id: "u_lin", name: "Lin Haoran", agent_name: "Lin's assistant" }, { user_id: "u_sofia", name: "Sofía Ramírez", agent_name: "Sofía's assistant" }];
const find = (q: string) => PEOPLE.filter((p) => p.name.toLowerCase().includes(q.toLowerCase()));

function assistant(gid: string, groups: GroupLike[]): GroupAssistant {
  const g = groups.find((x) => x.id === gid);
  const policy = g?.ai_policy ?? "humans_only";
  const enabled = !!s.assistants[gid];
  const working = enabled && policy !== "humans_only";
  return {
    group_id: gid, enabled, working, ai_policy: policy, can_manage: g?.my_role === "admin", agent_name: enabled ? "Group assistant" : null,
    reason: policy === "humans_only" ? "This group is for humans only, so no AI works here." : enabled ? null : "The assistant is off in this group.",
    ai_since: working ? "2026-12-01T10:00:00Z" : null, my_ai_opt_in: s.settings.ai_opt_in,
    reads_note: "It reads messages from people who turned AI on, written after AI was allowed here. It never reads older messages.",
    replies: !working ? "none" : policy === "post" ? "topic" : "private",
    commands: [{ command: "summarize", label: "Summarise the chat" }, { command: "quiz", label: "Quiz me on it" }],
    skills: [], usage: g?.my_role === "admin" ? usage() : null,
  };
}
type GroupLike = { id: string; name: string; ai_policy: string; my_role?: string | null };

export function agentsMock(method: string, path: string, body: unknown, query: Obj, groups: GroupLike[]): MockHit {
  const b = (body ?? {}) as Obj;
  const appr = /^\/(agents|byoagent)\/approvals(?:\/([^/]+)\/(approve|reject))?$/.exec(path);
  if (appr) {
    const [, from, id, decision] = appr;
    const all = from === "agents" ? [...s.approvals, ...s.outside] : s.outside;
    if (!id) return ok(all.filter((a) => !query.status || query.status === "all" || a.status === query.status));
    const a = all.find((x) => x.id === id);
    if (!a) return fail(404, "Not found");
    if (a.status !== "pending") return fail(409, "This was already decided.");
    a.status = decision === "approve" ? "approved" : "rejected";
    if (typeof b.text === "string") a.text = b.text;
    return ok(a);
  }
  if (!path.startsWith("/agents/") || path.startsWith("/agents/budgets")) return { hit: false };
  let m: RegExpExecArray | null;
  if (path === "/agents/settings") {
    if (method === "PUT") Object.assign(s.settings, b);
    return ok(s.settings);
  }
  if (path === "/agents/overview") {
    return ok({ ai_opt_in: s.settings.ai_opt_in, personal_agent: s.personal, pending_approvals: [...s.approvals, ...s.outside].filter((a) => a.status === "pending").length,
      room_invites: s.invites.length, usage: usage(), notice: s.notice });
  }
  if (path === "/agents/memory") {
    if (method === "DELETE") { const cleared = s.memory.length; s.memory = []; return ok({ cleared }); }
    return ok(s.memory);
  }
  if ((m = /^\/agents\/memory\/([^/]+)$/.exec(path)) && method === "DELETE") {
    if (!s.memory.some((x) => x.id === m![1])) return fail(404, "That is already cleared.");
    s.memory = s.memory.filter((x) => x.id !== m![1]);
    return ok({ cleared: 1 });
  }
  if (path === "/agents/audit") return ok(s.activity);
  if ((m = /^\/agents\/groups\/([^/]+)\/(assistant|ask)$/.exec(path))) {
    const gid = m[1]!;
    if (m[2] === "assistant") {
      if (method === "POST") {
        if (assistant(gid, groups).ai_policy === "humans_only" && b.enabled) return fail(400, "This group is for humans only. Change its AI setting first.");
        s.assistants[gid] = b.enabled !== false;
      }
      return ok(assistant(gid, groups));
    }
    const a = assistant(gid, groups);
    if (!a.working) return fail(404, a.reason ?? "The assistant is off in this group.");
    return ok({ answer: "Here is a short summary of the recent discussion about priors.", label: "AI", delivered: b.post && a.replies === "topic" ? "posted" : "response" });
  }
  if (path === "/agents/personal") {
    if (method === "DELETE") { s.personal = null; return ok({ status: "removed" }); }
    if (method === "GET") return s.personal ? ok(s.personal) : fail(404, "You have no assistant yet.");
    if (!s.settings.ai_opt_in) return needsAi();
    s.personal = { id: "agent_1", name: String(b.name ?? "Ada's assistant") };
    return ok(s.personal);
  }
  if (path === "/agents/personal/brief") {
    n += 1;
    const brief: Brief = { id: `br_${n}`, brief: "Your groups talked about priors for sparse counts and one new preprint.", period: b.period === "daily" ? "daily" : "weekly", created_at: at(0) };
    s.briefs = [brief, ...s.briefs];
    return ok(brief);
  }
  if (path === "/agents/personal/briefs") return ok(s.briefs.map(({ brief, ...x }) => ({ ...x, preview: brief?.slice(0, 60) })));
  if ((m = /^\/agents\/personal\/briefs\/([^/]+)$/.exec(path))) {
    const br = s.briefs.find((x) => x.id === m![1]);
    if (!br) return fail(404, "That brief is gone.");
    if (method === "DELETE") s.briefs = s.briefs.filter((x) => x !== br);
    return ok(br);
  }
  if (path === "/agents/personal/draft-groups") return ok(groups.filter((g) => g.ai_policy !== "humans_only").map((g) => ({ id: g.id, name: g.name })));
  if (path === "/agents/personal/drafts") {
    if (!s.personal) return fail(400, "Set up your assistant first.");
    n += 1;
    const group = groups.find((g) => g.id === b.group_id);
    const person = PEOPLE.find((p) => p.user_id === b.target_user_id);
    const d = draft({ id: `ap_new${n}`, created_at: at(0), text: `Draft: ${String(b.instructions || "a short note")}`,
      action: b.kind === "post" ? "post" : "intro_note", action_label: b.kind === "post" ? "Post in a group" : "Send an intro note",
      target: group ? { kind: "group", id: group.id, name: group.name, topic: (b.topic as string) ?? null } : { kind: "person", id: String(b.target_user_id), name: person?.name ?? "Lin Haoran" } });
    s.approvals = [d, ...s.approvals];
    return ok(d);
  }
  if (path === "/agents/personal/suggestions") return ok([{ user_id: "u_sofia", name: "Sofía Ramírez", why: "Works on hierarchical count models too.", score: 0.8 }]);
  if (path === "/agents/prescreen/candidates") return ok(find(String(query.q ?? "")));
  if (path === "/agents/rooms/candidates") return ok(find(String(query.q ?? "")));
  if (path === "/agents/prescreen" && method === "POST") {
    if (!s.settings.allow_prescreen) return fail(403, "Allow pre-screening in your AI settings first.");
    n += 1;
    const p = PEOPLE.find((x) => x.user_id === b.other_user_id) ?? PEOPLE[0]!;
    const ps: Prescreen = { id: `ps_${n}`, status: "running", error: null, with_user_id: p.user_id, with_name: p.name, started_by_me: true, turns: [], report: {}, created_at: at(0) };
    s.prescreens = [ps, ...s.prescreens];
    return ok(structuredClone(ps));
  }
  if (path === "/agents/prescreens") return ok(s.prescreens.map((p) => ({ ...p, turns: undefined })));
  if ((m = /^\/agents\/prescreen\/([^/]+)$/.exec(path))) {
    const ps = s.prescreens.find((x) => x.id === m![1]);
    if (!ps) return fail(404, "Not found");
    if (ps.status === "running") {
      Object.assign(ps, { status: "done", turns: [{ speaker: "mine", text: "What are you working on?" }, { speaker: "theirs", text: "Count models for single cells." }],
        report: { worth_it: true, text: "You share an interest in hierarchical count models." } });
    }
    return ok(ps);
  }
  if (path === "/agents/rooms" && method === "POST") {
    const ids = (b.user_ids as string[]) ?? [];
    if (ids.length + (b.include_mine ? 1 : 0) < 2) return fail(400, "A room needs at least two assistants.");
    n += 1;
    const seats = ids.map((id) => ({ agent_id: `agent_${id}`, agent_name: PEOPLE.find((p) => p.user_id === id)?.agent_name ?? "Assistant",
      owner_name: PEOPLE.find((p) => p.user_id === id)?.name ?? "Member", status: "invited" as const }));
    const room: Room = {
      group_id: `room_${n}`, name: String(b.name), question: String(b.question), status: "open", error: null, rounds_done: 0, max_rounds: Number(b.max_rounds ?? 3),
      summary: null, created_by_me: true, can_run: false, wait_reason: "Waiting for people to accept.", my_seat: b.include_mine ? "joined" : null,
      seats: [...(b.include_mine ? [{ agent_id: "agent_1", agent_name: "Ada's assistant", owner_name: "Ada Okafor", status: "joined" as const }] : []), ...seats],
      turns: [], created_at: at(0),
    };
    s.rooms = [room, ...s.rooms];
    return ok(room);
  }
  if (path === "/agents/rooms") return ok(s.rooms.map((r) => ({ ...r, turns: undefined })));
  if (path === "/agents/rooms/invites") return ok(s.invites);
  if ((m = /^\/agents\/rooms\/([^/]+)\/(accept|decline|leave)$/.exec(path))) {
    s.invites = s.invites.filter((i) => i.group_id !== m![1]);
    const room = s.rooms.find((r) => r.group_id === m![1]);
    const seat = m[2] === "accept" ? "joined" : m[2] === "leave" ? "left" : "declined";
    if (room) room.my_seat = seat;
    return ok({ group_id: m[1], my_seat: seat });
  }
  if ((m = /^\/agents\/rooms\/([^/]+)(\/run)?$/.exec(path))) {
    const room = s.rooms.find((r) => r.group_id === m![1]);
    if (!room) return fail(404, "That room is not available.");
    if (m[2]) {
      if (!room.can_run) return fail(409, room.wait_reason ?? "The room cannot run yet.");
      room.status = "running";
      return ok(structuredClone(room));
    }
    if (room.status === "running") {
      room.rounds_done += 1;
      room.turns = [...(room.turns ?? []), ...room.seats.filter((x) => x.status === "joined").map((x) => ({ round: room.rounds_done, agent_id: x.agent_id, agent_name: x.agent_name, text: "One option is a horseshoe prior." }))];
      room.status = room.rounds_done >= room.max_rounds ? "done" : "open";
      if (room.status === "done") Object.assign(room, { summary: "Both assistants favour shrinkage priors.", can_run: false });
    }
    return ok(room);
  }
  return { hit: false };
}
