// The Privacy page states how long AI material is kept. These numbers live in the services; the page must follow them.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";
import { PRIVACY } from "@/content/legal/privacy";
import { en } from "@/lib/i18n/en";
import { fr } from "@/lib/i18n/fr";

const py = (p: string) => readFileSync(join(process.cwd(), "../services/agora/modules", p), "utf8");
const text = JSON.stringify(PRIVACY.sections.find((s) => s.id === "ai"));

it("states the days the services really keep AI material", () => {
  const keep = Object.fromEntries([.../^KEEP_DAYS = \{(.+)\}/m.exec(py("agents/lifecycle.py"))![1]!.matchAll(/"(\w+)": (\d+)/g)].map((m) => [m[1], m[2]]));
  expect(keep.brief).toBe(keep.memory);
  expect(keep.approval).toBe(keep.memory);
  expect(text).toContain(`drafts you decided on, ${keep.memory} days`);
  expect(text).toContain(`pre-screening talks between assistants, ${keep.prescreen} days`);
  expect(text).toContain(`what AI did for you, ${keep.audit} days`);
  expect(text).toContain(`counts of AI use, ${keep.usage} days`);
  const connected = /AGORA_BYOAGENT_AUDIT_DAYS", "(\d+)"/.exec(py("byoagent/retention.py"))![1];
  expect(text).toContain(`what it did for ${connected} days`);
});

it("claims zero retention nowhere: that needs a signed agreement", () => {
  for (const t of [text, JSON.stringify(en), JSON.stringify(fr)]) expect(t).not.toMatch(/zero.data.retention|zero.retention|ne conservent aucune donnée/i);
});
