/** Mock of /v1/bots (services/agora/modules/bots). State resets with resetBots(). */
import type { Bot, Delivery, InstalledBot, OwnedBot, ReviewBot, SettingField } from "../bots";

type Obj = Record<string, unknown>;
export interface MockHit { hit: boolean; out?: unknown; status?: number; error?: string }

const SCHEDULE: SettingField[] = [
  { key: "topic", label: "Topic to post in", help: "Where its scheduled posts go.", type: "text", default: "papers", max_length: 60 },
  { key: "topics", label: "Research topics", help: "One per line.", type: "list", default: [], max_items: 10 },
  { key: "interval_seconds", label: "How often", type: "choice", default: 86400, options: [{ value: 86400, label: "Every day" }, { value: 604800, label: "Every week" }] },
];
const RECEIVE_ALL: SettingField = { key: "receive_all", label: "Read every message", help: "Only for members who allow it.", type: "boolean", default: false };

const base = (over: Partial<Bot> & Pick<Bot, "id" | "name" | "handle">): Bot => ({
  description: "", kind: "builtin", label: "Agora built-in bot", commands: [], is_public: true, status: "active", status_label: "On",
  review: { state: "agora", label: "Run by Agora" },
  permissions: { sees: ["Commands and mentions addressed to it"], does: ["Replies in the group"], warning: null }, settings_schema: [], help: [], ...over,
});

const catalogue = (): Bot[] => [
  base({ id: "b_bridge", name: "Agora Bridge", handle: "bridge", description: "Opens chats and posts summaries to the feed.", commands: ["/summary"], help: [{ command: "/summary", text: "Summarise the topic." }] }),
  base({ id: "b_arxiv", name: "arXiv Watcher", handle: "arxiv", description: "Posts new papers on the topics you choose.", commands: ["/arxiv"], settings_schema: SCHEDULE,
    help: [{ command: "/arxiv add <words>", text: "Watch new papers about these words." }], permissions: { sees: ["Commands addressed to it"], does: ["Posts new papers in the group"], warning: null } }),
  base({ id: "b_match", name: "Matcher", handle: "matcher", description: "Suggests people for a need you describe.", commands: ["/match"] }),
  base({ id: "b_quiz", name: "Journal Quiz", handle: "quiz", description: "A weekly quiz about a paper.", kind: "third_party", label: "Third-party bot (not run by Agora)",
    commands: ["/quiz"], review: { state: "not_checked", label: "Not checked by Agora" }, settings_schema: [RECEIVE_ALL],
    permissions: { sees: ["Messages addressed to it, with the sender's name"], does: ["Replies in the group"], warning: "Run by someone outside Agora. Do not share anything you would not give them." } }),
];

const owned = (b: Bot, over: Partial<OwnedBot> = {}): OwnedBot => ({
  ...b, webhook_url: "https://bots.example.org/hook", groups_count: 1, secret_rotated_at: null, old_secret_valid_until: null,
  delivery_health: { state: "ok", text: "Deliveries are arriving." }, can_enable: true, status_reason: null, ...over,
});

interface State { directory: Bot[]; mine: OwnedBot[]; installs: Record<string, InstalledBot[]>; deliveries: Record<string, Delivery[]>; review: ReviewBot[] }

function installed(b: Bot, config: Obj = {}, over: Partial<InstalledBot> = {}): InstalledBot {
  return { ...b, config, config_labels: labels(b, config), installed_at: "2026-12-10T09:00:00Z", installed_by: "Ada Okafor", can_manage: true,
    paused: null, shadowed_commands: [], shares_all_messages: config.receive_all === true, my_messages_shared: false, ...over };
}
function labels(b: Bot, config: Obj): { label: string; value: string }[] {
  return (b.settings_schema ?? []).filter((f) => config[f.key] !== undefined).map((f) => {
    const v = config[f.key];
    const option = f.options?.find((o) => o.value === v);
    return { label: f.label, value: option ? option.label : Array.isArray(v) ? v.join(", ") : typeof v === "boolean" ? (v ? "Yes" : "No") : String(v) };
  });
}

function seed(): State {
  const c = catalogue();
  const by = (id: string) => c.find((b) => b.id === id)!;
  return {
    directory: c,
    mine: [],
    installs: {
      g_bayes: [installed(by("b_bridge")), installed(by("b_arxiv"), { topics: ["stat.ME"] }), installed(by("b_quiz"))],
      g_plankton: [installed(by("b_bridge"), {}, { can_manage: false })],
    },
    deliveries: {},
    review: [{ ...by("b_quiz"), owner_name: "Lin Haoran", groups_count: 1, webhook_host: "quiz.example.org", created_at: "2026-12-01T10:00:00Z" }],
  };
}
let s = seed();
let n = 0;
export function resetBots(): void {
  s = seed();
  n = 0;
}

const ok = (out: unknown): MockHit => ({ hit: true, out });
const fail = (status: number, error: string): MockHit => ({ hit: true, status, error });
const now = () => new Date().toISOString();

export function botsMock(method: string, path: string, body: unknown): MockHit {
  if (!/^\/bots(\/|$)/.test(path) || /\/dm$|^\/bots\/dms$/.test(path)) return { hit: false };
  const b = (body ?? {}) as Obj;
  let m: RegExpExecArray | null;
  if ((m = /^\/bots\/groups\/([^/]+)$/.exec(path))) {
    const list = (s.installs[m[1]!] ??= []);
    if (method === "GET") return ok(list);
    const bot = s.directory.find((x) => x.id === b.bot_id) ?? s.mine.find((x) => x.id === b.bot_id);
    if (!bot) return fail(404, "bot not found");
    if (list.some((x) => x.id === bot.id)) return fail(409, "This bot is already in the group.");
    const row = installed(bot, (b.config ?? {}) as Obj);
    s.installs[m[1]!] = [...list, row];
    return ok({ bot: row });
  }
  if ((m = /^\/bots\/groups\/([^/]+)\/([^/]+)(\/sharing)?$/.exec(path))) {
    const [, gid, bid, sharing] = m;
    const row = s.installs[gid!]?.find((x) => x.id === bid);
    if (!row) return fail(404, "That bot is not in this group.");
    if (sharing) {
      row.my_messages_shared = b.allow === true;
      return ok(row);
    }
    if (method === "DELETE") {
      s.installs[gid!] = s.installs[gid!]!.filter((x) => x !== row);
      return ok({ status: "removed" });
    }
    const config: Obj = { ...row.config, ...(b.config as Obj) };
    for (const k of Object.keys(config)) if (config[k] === null) delete config[k];
    Object.assign(row, { config, config_labels: labels(row, config), shares_all_messages: config.receive_all === true });
    return ok(row);
  }
  if (path === "/bots/directory") return ok(s.directory);
  if (path === "/bots/mine") return ok(s.mine);
  if (path === "/bots/review") return ok(s.review);
  if (path === "/bots" && method === "POST") {
    const url = String(b.webhook_url ?? "");
    if (!url.startsWith("https://")) return fail(400, "The webhook address must start with https://.");
    if (s.mine.some((x) => x.name === b.name)) return fail(409, "That name is taken.");
    n += 1;
    const bot = owned(base({ id: `b_mine${n}`, name: String(b.name), handle: String(b.name).toLowerCase().replace(/\W+/g, "-"), kind: "third_party",
      label: "Third-party bot (not run by Agora)", description: String(b.description ?? ""), commands: (b.commands as string[]) ?? [],
      is_public: b.is_public === true, review: { state: "not_checked", label: "Not checked by Agora" } }),
    { webhook_url: url, groups_count: 0, delivery_health: { state: "unused", text: "Nothing has been sent to it yet." } });
    s.mine = [...s.mine, bot];
    return ok({ ...bot, webhook_secret: `whsec_mock_${n}_5f2c9a` });
  }
  if ((m = /^\/bots\/([^/]+)\/(review|suspend|unsuspend)$/.exec(path))) {
    const row = s.review.find((x) => x.id === m![1]);
    if (!row) return fail(404, "bot not found");
    if (m[2] === "review") row.review = b.decision === "approved" ? { state: "approved", label: "Checked by Agora" } : { state: "rejected", label: "Not accepted" };
    else Object.assign(row, m[2] === "suspend" ? { status: "suspended", status_label: "Stopped by Agora" } : { status: "disabled", status_label: "Off" });
    return ok(row);
  }
  m = /^\/bots\/([^/]+)(?:\/(rotate-secret|test|deliveries))?(?:\/([^/]+))?$/.exec(path);
  if (!m) return { hit: false };
  const bot = s.mine.find((x) => x.id === m![1]);
  if (!bot) return fail(404, "bot not found");
  const [, , sub, did] = m;
  if (sub === "rotate-secret") {
    const hours = typeof b.overlap_hours === "number" ? b.overlap_hours : 24;
    bot.secret_rotated_at = now();
    bot.old_secret_valid_until = hours ? new Date(Date.now() + hours * 3600_000).toISOString() : null;
    return ok({ webhook_secret: "whsec_mock_new_91ab3d", old_secret_valid_until: bot.old_secret_valid_until });
  }
  if (sub === "test") {
    if (bot.status !== "active") return fail(409, "Turn the bot on first.");
    n += 1;
    const d: Delivery = { id: `d_${n}`, trigger: "test", trigger_label: "Test", status: "waiting", status_label: "Waiting", attempts: 0, http_status: null,
      problem: null, duration_ms: null, reply: "none", reply_label: "No reply", created_at: now(), finished_at: null, next_attempt_at: null };
    s.deliveries[bot.id] = [d, ...(s.deliveries[bot.id] ?? [])];
    return ok(d);
  }
  if (sub === "deliveries") {
    const list = s.deliveries[bot.id] ?? [];
    // A waiting delivery arrives by the next look.
    for (const d of list) if (d.status === "waiting") Object.assign(d, { status: "delivered", status_label: "Delivered", attempts: 1, http_status: 200, duration_ms: 180, finished_at: now() });
    return ok(did ? list.find((d) => d.id === did) : list);
  }
  if (method === "GET") return ok(bot);
  if (method === "DELETE") {
    s.mine = s.mine.filter((x) => x !== bot);
    return ok({ status: "deleted", removed_from_groups: bot.groups_count });
  }
  const removed = (b.status === "disabled" || b.is_public === false) ? bot.groups_count : 0;
  Object.assign(bot, b, b.status ? { status_label: b.status === "active" ? "On" : "Off" } : {}, removed ? { groups_count: 0 } : {});
  return ok({ ...bot, removed_from_groups: removed });
}
