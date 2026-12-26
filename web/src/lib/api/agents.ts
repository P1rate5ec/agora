// Matches services/agora/modules/agents/router.py (and byoagent's approvals list). AI is off by default for private
// content (privacy promise). `action`, `status` and ids are for code only; the server sends words to show.
import { ApiError, http } from "./http";

export interface Approval {
  id: string;
  action: string;
  action_label: string;
  status: "pending" | "approved" | "rejected" | "expired";
  text: string | null;
  editable: boolean;
  target: { kind: "group" | "person"; id: string; name: string; topic?: string | null } | null;
  agent: { name: string; is_external: boolean };
  created_at: string;
  expires_at: string | null;
  fail_reason: string | null;
  context?: { kind: string; id: string; title: string; url: string } | null;
  /** Which list it came from, so approve and reject go back the same way. */
  source?: "agents" | "byoagent";
}

export interface AiSettings {
  ai_opt_in: boolean;
  allow_prescreen: boolean;
  allow_rooms: boolean;
  shareable_fields?: string[];
  shared_fields?: string[];
  tiers: Record<string, "fast" | "standard" | "deep">;
  tier_choices?: { key: string; label: string; tier: "fast" | "standard" | "deep" }[];
}

export interface PlainUsage { text: string; today_percent: number; month_percent: number; today_requests: number; resets_at: string | null; exhausted: boolean }
export interface Overview {
  ai_opt_in: boolean;
  personal_agent: { id: string; name: string } | null;
  pending_approvals: number;
  room_invites: number;
  usage: PlainUsage;
  /** Why no AI works on Agora right now, in one sentence; null when it does. */
  notice?: string | null;
}
/** What one group's assistant remembers of my questions. `private`: asked where only I saw the answer. */
export interface Memory {
  id: string; group_name: string | null; private: boolean; turns: { who: "you" | "assistant"; text: string }[]; earlier: string | null; updated_at: string; kept_until: string;
}
export interface Activity { action: string; action_label: string; agent_name: string | null; group_name: string | null; at: string }

export interface GroupAssistant {
  group_id: string;
  enabled: boolean;
  working: boolean;
  reason: string | null;
  ai_policy: string;
  can_manage: boolean;
  agent_name: string | null;
  ai_since: string | null;
  my_ai_opt_in: boolean;
  reads_note: string;
  replies: "topic" | "private" | "none";
  replies_note?: string;
  commands: { command: string; label: string }[];
  skills: { name: string; version: string | number }[];
  usage: PlainUsage | null;
}
export interface Answer { answer: string; label: string; delivered: "response" | "posted" | "dm" | "queued" | "none" }

export interface Brief { id: string | null; brief?: string; preview?: string; period: "daily" | "weekly"; created_at: string | null }
export interface Suggestion { user_id: string; name: string; why: string }
export interface Candidate { user_id: string; name: string; agent_name: string }
export interface Prescreen {
  id: string;
  status: "running" | "done" | "failed";
  error: string | null;
  with_user_id: string;
  with_name: string;
  started_by_me: boolean;
  turns?: { speaker: "mine" | "theirs"; text: string }[];
  report?: { worth_it?: boolean | null; text?: string };
  created_at: string;
}

export interface Seat { agent_id: string; agent_name: string; owner_name: string; status: "invited" | "joined" | "declined" | "left" }
export interface Room {
  group_id: string;
  name: string;
  question: string;
  status: "open" | "running" | "done";
  error: string | null;
  rounds_done: number;
  max_rounds: number;
  summary: string | null;
  created_by_me: boolean;
  can_run: boolean;
  wait_reason: string | null;
  my_seat: null | Seat["status"];
  seats: Seat[];
  turns?: { round: number; agent_id: string; agent_name: string; text: string }[];
  created_at: string;
}
export interface RoomInvite {
  group_id: string; name: string; question: string; invited_by: string; agent_name: string; max_rounds: number; invited_at: string; shares: string[];
}

const e = encodeURIComponent;

/** A part that is switched off answers 404; the other part's drafts still show. */
async function unlessOff(p: Promise<Approval[]>): Promise<Approval[] | null> {
  try {
    return await p;
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) return null;
    throw err;
  }
}

/** Drafts from the built-in assistant and from connected AI apps, as one list, newest first. */
export async function approvalList(status: "pending" | "history"): Promise<Approval[]> {
  const get = (path: string, s: string) => unlessOff(http.get<Approval[]>(path, { status: s }));
  const [own, ...outside] = await Promise.all([
    get("/agents/approvals", status === "pending" ? "pending" : "all"),
    ...(status === "pending" ? ["pending"] : ["approved", "rejected"]).map((s) => get("/byoagent/approvals", s)),
  ]);
  if (own === null && outside.every((x) => x === null)) throw new ApiError(404, "Approvals are not available right now.");
  const byId = new Map<string, Approval>();
  for (const a of outside.flatMap((x) => x ?? [])) byId.set(a.id, { ...a, source: "byoagent" });
  for (const a of own ?? []) byId.set(a.id, { ...a, context: byId.get(a.id)?.context, source: "agents" });
  return [...byId.values()]
    .filter((a) => (status === "pending") === (a.status === "pending"))
    .sort((a, b) => b.created_at.localeCompare(a.created_at));
}

export const agents = {
  approvals: approvalList,
  approve: (a: Approval, text?: string) => http.post<unknown>(`/${a.source ?? "agents"}/approvals/${e(a.id)}/approve`, text === undefined ? {} : { text }),
  reject: (a: Approval) => http.post<unknown>(`/${a.source ?? "agents"}/approvals/${e(a.id)}/reject`, {}),

  overview: () => http.get<Overview>("/agents/overview"),
  settings: () => http.get<AiSettings>("/agents/settings"),
  update: (s: Partial<AiSettings>) => http.put<AiSettings>("/agents/settings", s),
  memory: () => http.get<Memory[]>("/agents/memory"),
  forget: (id: string) => http.del<unknown>(`/agents/memory/${e(id)}`),
  forgetAll: () => http.del<unknown>("/agents/memory"),
  activity: () => http.get<Activity[]>("/agents/audit"),

  assistant: (groupId: string) => http.get<GroupAssistant>(`/agents/groups/${e(groupId)}/assistant`),
  setAssistant: (groupId: string, enabled: boolean) => http.post<GroupAssistant>(`/agents/groups/${e(groupId)}/assistant`, { enabled }),
  ask: (groupId: string, body: { text: string; topic?: string; post?: boolean }) => http.post<Answer>(`/agents/groups/${e(groupId)}/ask`, body),

  setUp: (name?: string) => http.post<unknown>("/agents/personal", name ? { name } : {}),
  rename: (name: string) => http.patch<unknown>("/agents/personal", { name }),
  removePersonal: () => http.del<unknown>("/agents/personal"),
  brief: (period: "daily" | "weekly") => http.post<Brief>("/agents/personal/brief", { period }),
  briefs: () => http.get<Brief[]>("/agents/personal/briefs"),
  readBrief: (id: string) => http.get<Brief>(`/agents/personal/briefs/${e(id)}`),
  deleteBrief: (id: string) => http.del<unknown>(`/agents/personal/briefs/${e(id)}`),
  draftGroups: () => http.get<{ id: string; name: string }[]>("/agents/personal/draft-groups"),
  draft: (body: { kind: "post" | "intro_note"; instructions: string; group_id?: string; topic?: string; target_user_id?: string }) =>
    http.post<Approval>("/agents/personal/drafts", body),
  suggestions: () => http.get<Suggestion[]>("/agents/personal/suggestions"),

  prescreenPeople: (q: string) => http.get<Candidate[]>("/agents/prescreen/candidates", { q: q || undefined }),
  prescreen: (otherUserId: string, turns: number) => http.post<Prescreen>("/agents/prescreen", { other_user_id: otherUserId, turns }),
  prescreens: () => http.get<Prescreen[]>("/agents/prescreens"),
  readPrescreen: (id: string) => http.get<Prescreen>(`/agents/prescreen/${e(id)}`),

  roomPeople: (q: string) => http.get<Candidate[]>("/agents/rooms/candidates", { q: q || undefined }),
  createRoom: (body: { name: string; question: string; user_ids: string[]; include_mine: boolean; max_rounds: number }) => http.post<Room>("/agents/rooms", body),
  rooms: () => http.get<Room[]>("/agents/rooms"),
  room: (groupId: string) => http.get<Room>(`/agents/rooms/${e(groupId)}`),
  roomInvites: () => http.get<RoomInvite[]>("/agents/rooms/invites"),
  answerInvite: (groupId: string, answer: "accept" | "decline" | "leave") => http.post<unknown>(`/agents/rooms/${e(groupId)}/${answer}`, {}),
  runRoom: (groupId: string, rounds: number) => http.post<Room>(`/agents/rooms/${e(groupId)}/run`, { rounds }),
};

/** Profile fields the AI may use, in words. */
export const FIELD_WORDS: Record<string, string> = {
  display_name: "your name", bio: "about you", fields: "research fields", methods: "methods", topics: "topics", career_stage: "career stage",
  goals: "goals", languages: "languages", timezone: "time zone", open_questions: "open questions", availability: "availability",
};
export const fieldWords = (keys: string[]) => keys.map((k) => FIELD_WORDS[k] ?? k.replace(/_/g, " "));
