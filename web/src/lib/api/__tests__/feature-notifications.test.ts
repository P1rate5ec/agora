// Every notification the AI, trust and lab features send opens a page that exists, and has an icon, a label and a row in Settings.
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { notificationLink, type Notification } from "@/lib/api/notifications";
import { glyphFor, kindLabelKey } from "@/components/notifications/notifKinds";
import { en } from "@/lib/i18n/en";
import { fr } from "@/lib/i18n/fr";

const FEATURE_KINDS = ["agents", "byoagent", "bots", "signedskills", "ftlabs", "humanhand", "overmyshoulder", "outsideear", "securemsg", "anomaly", "handover"];
const n = (kind: string, data: Record<string, unknown> = {}) => ({ id: "n", kind, source: "agora", title: "", body: "", data, read: false, created_at: "" }) as Notification;
const PAGES: [string, Record<string, unknown>, string][] = [
  ["agents.approval", {}, "/approvals"], ["agents.brief", { brief_id: "b" }, "/agents?brief=b"], ["agents.prescreen", {}, "/agents"],
  ["agents.room_invite", {}, "/agents/rooms"], ["agents.room_summary", { group_id: "g" }, "/agents/rooms/g"],
  ["agents.spend_limit", { link: "/feature-queues?tab=agents" }, "/feature-queues?tab=agents"], ["agents.spend_limit", {}, "/feature-queues?tab=agents"],
  ["group.ai_policy", { group_id: "g" }, "/chats/g"],
  ["bots.installed", { group_id: "g" }, "/chats/g"], ["bots.removed", { group_id: "g" }, "/chats/g"], ["bots.failing", { bot_id: "b" }, "/bots/b"], ["bots.status", {}, "/bots"],
  ["byoagent.group_access", { group_id: "g" }, "/chats/g/manage?open=ai"], ["byoagent.group_access_removed", { group_id: "g" }, "/connect-ai"],
  ["byoagent.prescreen", {}, "/connect-ai"], ["byoagent.draft_failed", {}, "/approvals"],
  ["securemsg.new", {}, "/secure"], ["securemsg.group_invite", {}, "/secure"], ["securemsg.new_device", {}, "/secure"], ["securemsg.device_approved", {}, "/secure"], ["securemsg.recovery", {}, "/secure"],
  ["signedskills.endorsed", { link: "/signed-skills/v" }, "/signed-skills/v"], ["signedskills.withdrawn", {}, "/signed-skills?tab=installed"],
  ["ftlabs.accepted", { link: "/fine-tuning-labs/e" }, "/fine-tuning-labs/e"], ["ftlabs.accepted", {}, "/fine-tuning-labs"],
  ["humanhand.signed", { link: "/human-hand/r" }, "/human-hand/r"], ["humanhand.signed", {}, "/human-hand"],
  ["outsideear.update", {}, "/outside-ear"],
  ["overmyshoulder.ping", { request_id: "r" }, "/over-my-shoulder"], ["overmyshoulder.matched", {}, "/over-my-shoulder"], ["overmyshoulder.completed", {}, "/over-my-shoulder"],
  ["overmyshoulder.cancelled", {}, "/over-my-shoulder"], ["overmyshoulder.left", {}, "/over-my-shoulder"], ["overmyshoulder.unanswered", {}, "/over-my-shoulder"],
  ["anomaly.match", { match_id: "m" }, "/anomaly-drawer/matches/m"], ["anomaly.introduced", {}, "/anomaly-drawer"],
  ["handover.offer", {}, "/unfinished-business?tab=offers"], ["handover.ready", {}, "/unfinished-business?tab=documents"],
  ["handover.interview", { interview_id: "i" }, "/unfinished-business/interviews/i"], ["handover.interest", {}, "/unfinished-business?tab=projects"],
];

/** Kinds written in the services' source, e.g. "handover.terms". */
function sourceKinds(): string[] {
  const root = join(process.cwd(), "../services/agora/modules");
  const out = new Set<string>();
  for (const m of FEATURE_KINDS) {
    for (const f of readdirSync(join(root, m)).filter((x) => x.endsWith(".py"))) {
      const src = readFileSync(join(root, m, f), "utf8");
      for (const x of src.matchAll(new RegExp(`(?:notify|_tell\\w*)\\([^"]*"(${m}\\.[a-z_]+)"`, "g"))) out.add(x[1]!);
    }
  }
  return [...out];
}

/** Does /a/b/c match a folder path under the app routes ([param] folders match anything)? */
function pageExists(path: string): boolean {
  let dirs = [join(process.cwd(), "src/app/(app)")];
  for (const part of path.split("?")[0]!.split("/").filter(Boolean)) {
    dirs = dirs.flatMap((d) => readdirSync(d, { withFileTypes: true }).filter((x) => x.isDirectory() && (x.name === part || /^\[\w+\]$/.test(x.name))).map((x) => join(d, x.name)));
  }
  return dirs.some((d) => existsSync(join(d, "page.tsx")));
}

describe("feature notifications", () => {
  it.each(PAGES)("%s %j opens %s", (kind, data, to) => {
    expect(notificationLink(n(kind, data))).toBe(to);
    expect(pageExists(to)).toBe(true);
  });

  it("covers every kind in the services' source", () => {
    const kinds = sourceKinds();
    expect(kinds.length).toBeGreaterThan(20);
    for (const k of kinds) {
      const to = notificationLink(n(k, { group_id: "g", bot_id: "b" }));
      expect(to, k).toBeTruthy();
      expect(pageExists(to!), `${k} -> ${to}`).toBe(true);
    }
  });

  it.each(FEATURE_KINDS)("%s has an icon, a label in both languages and never its raw name", (m) => {
    const key = kindLabelKey(n(`${m}.anything`)) as keyof typeof en;
    expect(key).toBe(`settings.notif.kind.${m}`);
    expect(en[key]).toBeTruthy();
    expect(fr[key]).toBeTruthy();
    expect(en[key]).not.toBe(m);
    expect(glyphFor(n(`${m}.anything`))).not.toBe("bell");
  });
});
