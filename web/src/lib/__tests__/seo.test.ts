// What crawlers and link previews are told: nothing is indexed unless the setting is on, and then only the public pages.
import { existsSync, readFileSync } from "node:fs";
import { NextRequest } from "next/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { proxy } from "@/proxy";
import robots from "@/app/robots";
import sitemap from "@/app/sitemap";
import { HELP_ARTICLES } from "@/content/help";
import { generateMetadata as landing } from "@/app/page";
import { generateMetadata as privacy } from "@/app/privacy/page";
import { indexingOn, mayIndex, publicMetadata, robotsHeader, SHARE_IMAGE, siteMetadata, webOrigin } from "@/lib/seo";

const ON = { AGORA_WEB_INDEXING: "1", AGORA_WEB_URL: "https://app.example.test" };
afterEach(() => vi.unstubAllEnvs());
const on = () => { for (const [k, v] of Object.entries(ON)) vi.stubEnv(k, v); };
const tag = (path: string) => proxy(new NextRequest(`https://app.example.test${path}`)).headers.get("X-Robots-Tag");
const PRIVATE = ["/home", "/chats/g1", "/profile/u_ada", "/signin", "/contact", "/status", "/licences", "/waitlist/confirm", "/desk/some-lab",
  "/help/a/b", "/privacy/x", "/kit-preview", "/meet/group/1"];

describe("indexing", () => {
  it("is off by default, everywhere, in the header and in the page", () => {
    vi.stubEnv("AGORA_WEB_INDEXING", "");
    for (const p of ["/", "/privacy", "/help/getting-started", ...PRIVATE]) expect(tag(p), p).toBe("noindex, nofollow");
    expect(landing().robots).toEqual({ index: false, follow: false });
    expect(sitemap()).toEqual([]);
    expect(robots().sitemap).toBeUndefined();
    for (const v of ["0", "no", "on?", undefined]) expect(indexingOn({ AGORA_WEB_INDEXING: v })).toBe(false);
  });

  it("switched on, covers the landing, help and legal pages and nothing else", () => {
    on();
    for (const p of ["/", "/privacy", "/terms", "/rules", "/help", "/help/whats-new", "/privacy/"]) expect(tag(p), p).toBeNull();
    for (const p of PRIVATE) expect(tag(p), p).toBe("noindex, nofollow");
    expect(privacy().robots).toEqual({ index: true, follow: true });
    expect(siteMetadata().robots).toEqual({ index: false, follow: false });  // the default for every other page
    expect(publicMetadata({ path: "/contact", title: "x", description: "y" }).robots).toEqual({ index: false, follow: false });
  });

  it("lists only indexable pages in the sitemap, and no article about a feature that may be off", () => {
    on();
    const urls = sitemap().map((u) => u.url);
    expect(urls).toContain("https://app.example.test/");
    for (const u of urls) expect(mayIndex(new URL(u).pathname), u).toBe(true);
    for (const a of HELP_ARTICLES.filter((x) => x.module)) expect(urls.some((u) => u.endsWith(`/help/${a.slug}`))).toBe(false);
    expect(robots().sitemap).toBe("https://app.example.test/sitemap.xml");
  });

  it("robots.txt keeps the public pages readable (or nobody would see the noindex) and lets previews in", () => {
    const rules = robots().rules as { userAgent: string | string[]; allow?: string | string[]; disallow?: string }[];
    const all = rules.find((r) => r.userAgent === "*")!;
    expect(all.disallow).toBe("/");
    expect(all.allow).toEqual(expect.arrayContaining(["/$", "/privacy", "/share/"]));
    expect(rules.find((r) => r.userAgent.includes("Twitterbot"))!.disallow).toBeUndefined();
  });

  it("keeps the nonce policy on every page", () => {
    expect(proxy(new NextRequest("https://app.example.test/")).headers.get("Content-Security-Policy")).toMatch(/script-src 'self' 'nonce-/);
    expect(robotsHeader("/", ON)).toBeNull();
  });
});

describe("link previews", () => {
  it("have a title, a description and an image that exists at the size it claims", () => {
    const m = landing();
    for (const card of [m.openGraph!, m.twitter!]) {
      expect(card.title).toBeTruthy();
      expect(card.description).toBeTruthy();
      expect(card.images).toEqual([SHARE_IMAGE]);
    }
    expect((m.twitter as { card: string }).card).toBe("summary_large_image");
    const file = `public${SHARE_IMAGE.url}`;
    expect(existsSync(file)).toBe(true);
    const png = readFileSync(file);
    expect([png.readUInt32BE(16), png.readUInt32BE(20)]).toEqual([SHARE_IMAGE.width, SHARE_IMAGE.height]);
    expect(png.length).toBeLessThan(300_000);
  });

  it("make no claims: no numbers, engine names or age", () => {
    const words = JSON.stringify([landing(), privacy()].map((m) => [m.title, m.description, m.openGraph?.title, m.openGraph?.description]));
    expect(words).not.toMatch(/\d|zulip|mastodon|\bAI\b|proven|best|leading/i);
  });

  it("use the configured address, never a guess from the request", () => {
    expect(webOrigin({ AGORA_WEB_URL: "https://app.example.test/x" })).toBe("https://app.example.test");
    expect(webOrigin({ NEXT_PUBLIC_API_URL: "https://api.example.test" })).toBe("https://app.example.test");
    expect(webOrigin({ NEXT_PUBLIC_API_URL: "http://localhost:8000" })).toBe("http://localhost:3000");
    expect(webOrigin({ AGORA_WEB_URL: "javascript:alert(1)" })).toBe("http://localhost:3000");
  });
});
