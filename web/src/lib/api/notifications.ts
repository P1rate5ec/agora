// Matches services/agora/modules/notifications/router.py (merged list: source agora | chat | feed).
import { evidenceLink } from "@/lib/evidence/links";
import { http } from "./http";
import { FEATURES } from "../features";
import { chatsHref } from "../chatLinks";
import { safeAppPath } from "../auth/returnTo";

export interface Notification {
  id: string;
  kind: string;
  source: "agora" | "chat" | "feed";
  title: string;
  body: string;
  data: Record<string, unknown>;
  read: boolean;
  created_at: string;
  /** Who did it, only for kinds where naming a human is the point (connect request, accepted, group invite, chat
   * message), as the recipient may see them; null otherwise (never guess one from `data`). */
  actor?: NotificationActor | null;
}
export interface NotificationActor { user_id: string; display_name: string }
export type ChannelFlags = { in_app: boolean; push: boolean; email_digest: boolean; /** At once, only for `email_kinds`. */ email?: boolean };
export interface NotificationPrefs {
  kinds: Record<string, Partial<ChannelFlags>>;
  defaults: ChannelFlags;
  /** Kinds Agora can e-mail at once (all others: digest only). Absent on an older API. */
  email_kinds?: string[];
  /** Language of the e-mail Agora sends; null: never chosen (both languages). */
  language?: "en" | "fr" | null;
  quiet_start: string | null;
  quiet_end: string | null;
  timezone: string | null;
  push_include_body: boolean;
  /** Pause all: ISO end time, or null (see paused_indefinitely). Security notices are never paused. */
  paused_until?: string | null;
  paused_indefinitely?: boolean;
  email_include_body?: boolean;
  email_opt_out?: boolean;
}

const e = encodeURIComponent;
const str = (v: unknown): string | null => (typeof v === "string" && v ? v : null);
/** Kinds without a module prefix (core flows) -> page. */
const PLAIN: Record<string, string> = {
  connect_request: "/requests", request_accepted: "/requests", interview_rating_due: "/requests",
  group_interview: "/requests", group_interview_decision: "/requests", group_invite: "/chats",
  group_join_request: "/chats", group_join_approved: "/chats", club_session_reminder: "/paper-rooms?tab=clubs",
  club_session_scheduled: "/paper-rooms?tab=clubs", club_session_moved: "/paper-rooms?tab=clubs", club_session_cancelled: "/paper-rooms?tab=clubs", blindvalidation: "/blind-validation", outsidetesters: "/outside-testers", ifwevanish: "/if-we-vanish",
};
/** Module prefixes whose screen is not the registry entry of the same module. */
const CUSTOM: Record<string, string> = {
  escrow: "/escrow", ideamarket: "/idea-market", tickles: "/tickles", vault: "/vault", moderation: "/settings",
  requests: "/requests", matching: "/discover", feed: "/home", groups: "/chats",
  reputation: "/reputation", securemsg: "/secure", outsideear: "/outside-ear", overmyshoulder: "/over-my-shoulder",
  humanhand: "/human-hand", ftlabs: "/fine-tuning-labs", signedskills: "/signed-skills", anomaly: "/anomaly-drawer", byoagent: "/connect-ai", makingof: "/making-of",
};

/** Publishing: a reviewer's own invitation, the editor desk, a journal, or the manuscript (on the tab it is about). */
function publishingLink(kind: string, d: Record<string, unknown>): string {
  const [invitation, journal, paper, manuscript] = [str(d.invitation_id), str(d.journal_id), str(d.submission_id), str(d.manuscript_id)];
  if (invitation) return `/publishing/reviews/${e(invitation)}`;
  if (journal) return `/publishing/journals/${e(journal)}${paper ? `/papers/${e(paper)}` : ""}`;
  if (!manuscript || kind === "publishing.draft_deleted" || kind === "publishing.author_removed") return "/publishing";
  const tab = kind === "publishing.review_submitted" ? "?tab=reviews" : kind === "publishing.author_left" ? "?tab=authors" : paper ? "?tab=journal" : "";
  return `/publishing/${e(manuscript)}${tab}`;
}
/** Module prefixes whose notifications open one item: its id in `data`, and the page it opens under. */
const ITEM: Record<string, { id: string; path: string }> = {
  referee: { id: "session_id", path: "/forgetful-referee" },
  score: { id: "proposal_id", path: "/score" },
  travelinganalysis: { id: "package_id", path: "/traveling-analysis" },
};

/** Missing Piece (requests, team invites, replications) and Pilot Match: the record itself, on the side of the reader. */
function labsLink(kind: string, d: Record<string, unknown>): string {
  const [request, challenge, pilot, invite] = [str(d.request_id), str(d.challenge_id), str(d.pilot_id), str(d.invite_id)];
  if (kind.startsWith("pilotmatch.")) {
    if (pilot) return `/pilot-match/${e(pilot)}`;  // only the maker's notices carry the pilot
    return invite ? `/pilot-match/invites/${e(invite)}` : "/pilot-match";
  }
  if (challenge) return `/replicate/${e(challenge)}`;
  if (kind === "missingpiece.team_invite" || kind === "missingpiece.team_ask") return "/opportunities?tab=invites";
  if (kind === "missingpiece.team_answer" || kind === "missingpiece.team_interest") return "/opportunities?tab=teams";
  return request ? `/missing-piece/${e(request)}` : "/missing-piece";
}

/** Handover kinds open the matching tab, on the group they are about; a request to write one opens that handover. */
function handoverLink(kind: string, interviewId: string | null, groupId: string | null): string {
  if (kind === "handover.interview" && interviewId) return `/unfinished-business/interviews/${e(interviewId)}`;
  const tab = kind === "handover.ready" ? "documents" : kind === "handover.interest" ? "projects"
    : kind === "handover.agreed" ? "projects" : "offers";
  return `/unfinished-business?tab=${tab}${groupId && tab !== "offers" ? `&group=${e(groupId)}` : ""}`;
}

/** In-app link for a notification (review 736d350 #14: no notifier sets `data.link`, so derive it from the kind and
 * the ids in `data`). A same-site `data.link` ("/x", not "//host") still wins. Unknown kinds: null (title without a link). */
/** AI assistant and bot notifications open the screen where the member can act on them. */
function aiLink(kind: string, d: Record<string, unknown>): string | null {
  const id = (k: string) => (str(d[k]) ? e(str(d[k])!) : null);
  if (kind === "agents.approval" || kind === "byoagent.draft_failed") return "/approvals";
  if (kind === "agents.brief") return id("brief_id") ? `/agents?brief=${id("brief_id")}` : "/agents";
  if (kind === "agents.prescreen") return id("prescreen_id") ? `/agents?prescreen=${id("prescreen_id")}` : "/agents";
  if (kind === "agents.spend_limit") return "/feature-queues?tab=agents";
  if (kind === "group.ai_policy") return id("group_id") ? `/chats/${id("group_id")}` : null;
  if (kind === "agents.room_invite") return "/agents/rooms";
  if (kind === "agents.room_summary") return id("group_id") ? `/agents/rooms/${id("group_id")}` : "/agents/rooms";
  if (kind === "bots.installed" || kind === "bots.removed") return id("group_id") ? `/chats/${id("group_id")}` : null;
  if (kind === "bots.failing" || kind === "bots.status") return id("bot_id") ? `/bots/${id("bot_id")}` : "/bots";
  return null;
}

export function notificationLink(n: Notification): string | null {
  const d = n.data ?? {};
  const explicit = safeAppPath(str(d.link));  // same-site only: "//host" would leave Agora
  if (explicit) return explicit;
  const prefix = n.kind.includes(".") ? n.kind.split(".")[0]! : n.kind.startsWith("escrow_") ? "escrow" : "";
  const ai = aiLink(n.kind, d);
  if (ai) return ai;
  const evidence = evidenceLink(n.kind, d);
  if (evidence) return evidence;
  const deal = str(d.deal_id);
  if (deal) return `/escrow/${e(deal)}`;
  // A member's own AI: admins see it on the group, the member on Connect your AI.
  if (n.kind === "byoagent.group_access" && str(d.group_id)) return `/chats/${e(str(d.group_id)!)}/manage?open=ai`;
  if (n.kind === "byoagent.group_access_removed" || n.kind === "byoagent.prescreen") return "/connect-ai";
  // Chat messages land on the same conversation the Chats list shows (Kimi chat contract).
  const conversation = n.source === "chat" ? str(d.conversation_id) ?? str(d.channel_id) : null;
  if (conversation) return chatsHref(conversation);
  const group = str(d.group_id);
  if (group && (n.source === "chat" || prefix === "groups" || n.kind.startsWith("group_") || n.kind.startsWith("club_"))) {
    return `/chats/${e(group)}`;
  }
  if (prefix === "payments" && group) return `/payments?group=${e(group)}`;
  if (prefix === "lookthenpay" && str(d.purchase_id)) return `/look-then-pay/purchases/${e(str(d.purchase_id)!)}`;
  if (prefix === "ideamarket" && str(d.match_id)) return `/idea-market/matches/${e(str(d.match_id)!)}`;
  if (prefix === "ideamarket" && str(d.idea_id)) return `/idea-market/${e(str(d.idea_id)!)}`;
  if (prefix === "houseexam" && str(d.exam_id)) return `/house-exam/${e(str(d.exam_id)!)}${str(d.run_id) ? `?run=${e(str(d.run_id)!)}` : ""}`;
  if (n.kind === "fieldverdict.question_paused") return "/field-verdict?tab=questions";
  if (n.kind === "blindvalidation" && str(d.study_id)) return `/blind-validation/${e(str(d.study_id)!)}`;
  if (n.kind === "outsidetesters" && str(d.programme_id)) return `/outside-testers/${e(str(d.programme_id)!)}`;
  if (prefix === "anomaly" && str(d.match_id)) return `/anomaly-drawer/matches/${e(str(d.match_id)!)}`;
  if (prefix === "tickles" && str(d.tickle_id)) return `/tickles/${e(str(d.tickle_id)!)}`;
  if (prefix === "governance") return n.kind === "governance.vote_opened" ? `/governance${group ? `?group=${e(group)}` : ""}` : "/governance?tab=disputes";
  if (prefix === "publishing") return publishingLink(n.kind, d);
  const item = ITEM[prefix];
  if (item && str(d[item.id])) return `${item.path}/${e(str(d[item.id])!)}`;
  if (prefix === "makingof" && str(d.story_id)) return `/making-of/${e(str(d.story_id)!)}`;
  if (prefix === "folklore") return n.kind === "folklore.status" ? "/folklore?tab=mine" : "/folklore?tab=review";
  if (prefix === "missingpiece" || prefix === "pilotmatch") return labsLink(n.kind, d);
  if (prefix === "frontdesk") {
    // The answer to a question I asked (any desk), or my own desk with the question that waits.
    if (n.kind === "frontdesk.answer") return "/front-desk?tab=asked";
    const desk = n.kind === "frontdesk.helper" ? null : str(d.desk_id);
    const question = str(d.question_id);
    return desk ? `/front-desk?desk=${e(desk)}${question ? `&q=${e(question)}` : ""}` : "/front-desk";
  }
  if (n.kind === "coldread.reading" && str(d.submission_id)) return `/cold-read?abstract=${e(str(d.submission_id)!)}`;
  if (prefix === "settleit" && str(d.dispute_id)) return `/settle-it/${e(str(d.dispute_id)!)}`;
  if (n.source === "feed") return "/home";
  if (n.source === "chat") return "/chats";
  if (prefix === "handover") return handoverLink(n.kind, str(d.interview_id), str(d.group_id));
  if (PLAIN[n.kind]) return PLAIN[n.kind]!;
  if (CUSTOM[prefix]) return CUSTOM[prefix]!;
  const f = prefix ? FEATURES.find((x) => x.module === prefix) : undefined;
  return f ? `/${f.slug}` : null;
}

export const notifications = {
  list: async (unreadOnly = false) =>
    (await http.get<{ items: Notification[]; unread_count: number }>("/notifications", { unread_only: unreadOnly || undefined })).items,
  /** One page; `next_before` (null on the last page) goes back in as `before` for older items. */
  page: (before?: string | null) =>
    http.get<{ items: Notification[]; unread_count: number; next_before?: string | null }>("/notifications", { before: before ?? undefined }),
  unreadCount: async () => (await http.get<{ unread_count: number }>("/notifications/unread-count")).unread_count,
  markRead: (id: string) => http.post<unknown>(`/notifications/${encodeURIComponent(id)}/read`),
  markAllRead: () => http.post<unknown>("/notifications/read-all"),
  prefs: () => http.get<NotificationPrefs>("/notifications/preferences"),
  setPrefs: (p: Partial<Pick<NotificationPrefs, "kinds" | "quiet_start" | "quiet_end" | "timezone" | "push_include_body" | "language">>) =>
    http.put<NotificationPrefs>("/notifications/preferences", p),
};
