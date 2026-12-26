// The table of notification kinds agrees with the web app: icons, pages, features, and a name for every switch.
import { existsSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { switchLabel } from "@/components/settings/SettingsForms";
import { GLYPHS } from "@/lib/glyphs";
import { en } from "@/lib/i18n/en";
import { fr } from "@/lib/i18n/fr";
import { moduleForPath } from "@/lib/release";
import { notificationLink, type Notification } from "../notifications";
import { CATEGORIES, KIND_TABLE, kindInfo, pageFeature, switches, tableLink } from "../notifTable";

const kinds = Object.values(KIND_TABLE).flatMap((m) => [...(m.prefix ? [`${m.prefix}x`] : []), ...Object.keys(m.kinds)]);
const pages = [...new Set(Object.values(KIND_TABLE).flatMap((m) => [m.to, ...Object.values(m.kinds).map((k) => k.to ?? [])].flat()))];

function pageExists(path: string): boolean {
  let dirs = [join(process.cwd(), "src/app/(app)")];
  for (const part of path.split(/[?#]/)[0]!.split("/").filter(Boolean)) {
    dirs = dirs.flatMap((d) => readdirSync(d, { withFileTypes: true }).filter((x) => x.isDirectory() && (x.name === part || /^\[[\w.]+\]$/.test(x.name))).map((x) => join(d, x.name)));
  }
  return dirs.some((d) => existsSync(join(d, "page.tsx")));
}

describe("table of notification kinds", () => {
  it("every icon is one of ours and every category has a name in both languages", () => {
    for (const k of kinds) expect(GLYPHS, k).toHaveProperty([kindInfo(k)!.icon]);
    for (const c of CATEGORIES) {
      expect(en).toHaveProperty([`settings.notif.cat.${c}`]);
      expect(fr).toHaveProperty([`settings.notif.cat.${c}`]);
    }
  });

  it("every page exists and needs the feature the table says", () => {
    for (const p of pages) {
      const path = p.replace(/\{\w+\}/g, "x");
      expect(pageExists(path), p).toBe(true);
      const needs = moduleForPath(path.split(/[?#]/)[0]!);
      if (needs) expect(pageFeature(path) ?? needs, p).toBe(needs);
    }
  });

  it("every switch has a name, never its raw key", () => {
    const nameless = switches().map((s) => s.key).filter((k) => { const label = switchLabel(k, (m) => en[m]); return !label || label === k; });
    expect(nameless).toEqual([]);
  });

  it("the server's answer wins, also when it is none", () => {
    const n = (over: Partial<Notification>) => ({ id: "n", kind: "escrow_funded", source: "agora", title: "", body: "", data: { deal_id: "d" }, read: false, created_at: "", ...over }) as Notification;
    expect(notificationLink(n({}))).toBe("/escrow/d");
    expect(notificationLink(n({ link: "/escrow/other" }))).toBe("/escrow/other");
    expect(notificationLink(n({ link: null }))).toBeNull();
    expect(notificationLink(n({ link: "//evil.example" }))).toBeNull();
    expect(tableLink("nobody.knows", {})).toBeNull();
  });
});
