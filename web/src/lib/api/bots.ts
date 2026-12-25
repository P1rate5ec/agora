// Matches services/agora/modules/bots/router.py. Every text field the server sends is ready to show; `id`, `status`,
// `kind` and setting `key` values are for code only.
import { http } from "./http";

export interface SettingField {
  key: string;
  label: string;
  help?: string;
  type: "text" | "list" | "boolean" | "choice";
  default?: unknown;
  max_length?: number;
  max_items?: number;
  options?: { value: string | number; label: string }[];
}

export interface Bot {
  id: string;
  name: string;
  handle: string;
  description: string;
  kind: string;
  label: string;
  commands: string[];
  is_public: boolean;
  status: string;
  status_label?: string;
  review?: { state: "agora" | "not_checked" | "approved" | "rejected"; label: string };
  permissions?: { sees: string[]; does: string[]; warning: string | null };
  settings_schema?: SettingField[];
  help?: { command: string; text: string }[];
  config?: Record<string, unknown>;
}

export interface OwnedBot extends Bot {
  webhook_url: string;
  groups_count: number;
  secret_rotated_at: string | null;
  old_secret_valid_until: string | null;
  delivery_health: { state: "ok" | "failing" | "unused"; text: string };
  can_enable: boolean;
  status_reason: string | null;
}

export interface InstalledBot extends Bot {
  config_labels?: { label: string; value: string }[];
  installed_at?: string;
  installed_by?: string | null;
  can_manage?: boolean;
  paused?: string | null;
  shadowed_commands?: string[];
  shares_all_messages?: boolean;
  my_messages_shared?: boolean;
}

export interface Delivery {
  id: string;
  trigger: string;
  trigger_label: string;
  status: "waiting" | "delivered" | "failed" | "expired" | "cancelled";
  status_label: string;
  attempts: number;
  http_status: number | null;
  problem: string | null;
  duration_ms: number | null;
  reply: "posted" | "none" | "not_posted";
  reply_label: string;
  created_at: string;
  finished_at: string | null;
  next_attempt_at: string | null;
}

export interface BotDm {
  conversation_id: string;
  bot: Bot;
  created: boolean;
}

export interface BotIn {
  name: string;
  webhook_url: string;
  description?: string;
  commands?: string[];
  is_public?: boolean;
}
export type BotPatch = Partial<Omit<BotIn, "name">> & { status?: "active" | "disabled" };

export interface ReviewBot extends Bot {
  owner_name: string;
  groups_count: number;
  webhook_host: string;
  created_at: string;
}

const e = encodeURIComponent;

export const bots = {
  forGroup: (groupId: string) => http.get<InstalledBot[]>(`/bots/groups/${e(groupId)}`),
  directory: () => http.get<Bot[]>("/bots/directory"),
  install: (groupId: string, body: { bot_id: string; config?: Record<string, unknown> }) =>
    http.post<{ bot: InstalledBot }>(`/bots/groups/${e(groupId)}`, body),
  configure: (groupId: string, botId: string, config: Record<string, unknown>) =>
    http.patch<InstalledBot>(`/bots/groups/${e(groupId)}/${e(botId)}`, { config }),
  uninstall: (groupId: string, botId: string) => http.del<unknown>(`/bots/groups/${e(groupId)}/${e(botId)}`),
  share: (groupId: string, botId: string, allow: boolean) =>
    http.post<InstalledBot>(`/bots/groups/${e(groupId)}/${e(botId)}/sharing`, { allow }),
  // The chat engine lets only Agora start direct messages: Agora opens member + bot + its own bridge bot.
  openDm: (botId: string) => http.post<BotDm>(`/bots/${e(botId)}/dm`),
  myDms: () => http.get<BotDm[]>("/bots/dms"),

  // Bot developers.
  mine: () => http.get<OwnedBot[]>("/bots/mine"),
  get: (botId: string) => http.get<OwnedBot>(`/bots/${e(botId)}`),
  register: (body: BotIn) => http.post<Bot & { webhook_secret: string }>("/bots", body),
  update: (botId: string, body: BotPatch) => http.patch<OwnedBot & { removed_from_groups: number }>(`/bots/${e(botId)}`, body),
  rotate: (botId: string, overlapHours: number) =>
    http.post<{ webhook_secret: string; old_secret_valid_until: string | null }>(`/bots/${e(botId)}/rotate-secret`, { overlap_hours: overlapHours }),
  remove: (botId: string) => http.del<{ removed_from_groups: number }>(`/bots/${e(botId)}`),
  test: (botId: string) => http.post<Delivery>(`/bots/${e(botId)}/test`),
  deliveries: (botId: string) => http.get<Delivery[]>(`/bots/${e(botId)}/deliveries`, { limit: 50 }),
  delivery: (botId: string, id: string) => http.get<Delivery>(`/bots/${e(botId)}/deliveries/${e(id)}`),

  // Staff (moderators).
  reviewQueue: () => http.get<ReviewBot[]>("/bots/review"),
  review: (botId: string, decision: "approved" | "rejected", note?: string) =>
    http.post<ReviewBot>(`/bots/${e(botId)}/review`, { decision, ...(note ? { note } : {}) }),
  suspend: (botId: string, reason: string) => http.post<ReviewBot>(`/bots/${e(botId)}/suspend`, { reason }),
  unsuspend: (botId: string) => http.post<ReviewBot>(`/bots/${e(botId)}/unsuspend`),
};
