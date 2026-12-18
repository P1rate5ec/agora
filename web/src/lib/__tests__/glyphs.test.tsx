import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { ACTION_GLYPHS, GLYPHS, GLYPH_PATHS, GROUP_GLYPHS, ROUTE_GLYPHS, STATUS_GLYPHS, glyphForPath, statusGlyph } from "../glyphs";
import { FEATURES, NAV_GROUPS } from "../features";
import { MAIN_NAV } from "../nav";
import { Glyph } from "@/components/Glyph";
import { EmptyState, StatusTag } from "@/components/ui";

const source = JSON.parse(readFileSync(path.resolve(import.meta.dirname, "../../../../infra/branding/glyphs.json"), "utf8"));

describe("glyph map", () => {
  it("matches infra/branding/glyphs.json (run infra/branding/scripts/gen-glyphs.mjs after editing it)", () => {
    const fromTs = Object.fromEntries(Object.entries(GLYPHS).map(([k, g]) => [k, { icon: g.icon, en: g.en }]));
    expect(fromTs).toEqual(source.glyphs);
    expect(ROUTE_GLYPHS).toEqual(source.routes);
    expect(GROUP_GLYPHS).toEqual(source.groups);
    expect(STATUS_GLYPHS).toEqual(source.status);
    expect(ACTION_GLYPHS).toEqual(source.actions);
  });

  // S8 (design review 2026-12-12): one glyph per meaning. A nav destination, the search and tools pages, an action
  // (like, report, block, content warning...) and a settings section must never share an icon with a different
  // meaning; a tool page must not reuse a destination's or an action's icon either. Same meaning, same icon is fine:
  // the settings section about a destination (Feed and AI = Home, Notifications = Alerts, Help = Help) says so here.
  const SAME_MEANING: Record<string, string> = {
    "settings.feed": "/home", "settings.notifications": "/notifications", "settings.help": "/help", discuss: "/chats", compose: "edit",
  };
  it("gives each meaning its own glyph across nav destinations, actions and settings sections", () => {
    const meaningOf = (k: string) => SAME_MEANING[k] ?? k;
    const owners = new Map<string, Set<string>>();
    const add = (k: string, g: string | undefined) => {
      expect(g, `${k} has no glyph`).toBeDefined();
      owners.set(g!, (owners.get(g!) ?? new Set()).add(meaningOf(k)));
    };
    for (const n of MAIN_NAV) add(n.href, ROUTE_GLYPHS[n.href]);
    for (const h of ["/search", "/tools"]) add(h, ROUTE_GLYPHS[h]);
    for (const [k, g] of Object.entries(ACTION_GLYPHS)) add(k, g);
    const clashes = [...owners].filter(([, m]) => m.size > 1).map(([g, m]) => `${GLYPHS[g as keyof typeof GLYPHS].icon} (${g}): ${[...m].join(", ")}`);
    expect(clashes, "one glyph per meaning (edit infra/branding/glyphs.json)").toEqual([]);
    const taken = new Set(owners.keys());
    const toolClashes = FEATURES.map((f) => `/${f.slug}`).filter((h) => taken.has(ROUTE_GLYPHS[h]!))
      .map((h) => `${h} reuses ${ROUTE_GLYPHS[h]} (${[...owners.get(ROUTE_GLYPHS[h]!)!].join(", ")})`);
    expect(toolClashes, "a tool reuses a destination's or an action's glyph").toEqual([]);
  });

  it("uses each icon once, and every icon has path data", () => {
    const icons = Object.values(GLYPHS).map((g) => g.icon);
    expect(new Set(icons).size).toBe(icons.length);
    for (const [k, shapes] of Object.entries(GLYPH_PATHS)) {
      expect(shapes.length, k).toBeGreaterThan(0);
      for (const s of shapes) expect(s.d, k).toMatch(/^[Mm]/);
    }
  });

  // The founder (2026-12-18): no kanji, kana or other CJK characters as icons or decoration anywhere in the app.
  // Only the motto (アイデアの自由市場, his choice) may use Japanese.
  it("has no kanji or kana outside the motto", () => {
    const cjk = /[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]/;
    const root = path.resolve(import.meta.dirname, "../..");
    const offenders: string[] = [];
    const walk = (dir: string) => {
      for (const e of readdirSync(dir, { withFileTypes: true })) {
        const f = path.join(dir, e.name);
        if (e.isDirectory()) { if (e.name !== "__tests__") walk(f); continue; }
        if (!/\.(tsx?|css)$/.test(e.name)) continue;
        readFileSync(f, "utf8").split("\n").forEach((line, i) => {
          if (!cjk.test(line) || line.includes("MOTTO") || /^\s*(\/\/|\/?\*)/.test(line)) return;
          offenders.push(`${path.relative(root, f)}:${i + 1}`);
        });
      }
    };
    walk(root);
    expect(offenders).toEqual(["components/CodePrefs.tsx:8"]);
  });

  it("covers every main nav item, tool and tools group", () => {
    for (const n of MAIN_NAV) expect(ROUTE_GLYPHS[n.href], n.href).toBeDefined();
    for (const f of FEATURES) expect(ROUTE_GLYPHS[`/${f.slug}`], f.slug).toBeDefined();
    for (const g of NAV_GROUPS) expect(GROUP_GLYPHS[g], g).toBeDefined();
  });

  it("resolves nested paths and status words", () => {
    expect(glyphForPath("/escrow/d1")).toBe("deposit");
    expect(glyphForPath("/nowhere")).toBeUndefined();
    expect(statusGlyph("Pending")).toBe("wait");
    expect(statusGlyph("whatever")).toBeUndefined();
    expect(statusGlyph(3)).toBeUndefined();
  });
});

describe("Glyph", () => {
  it("draws a decorative Material icon in the text colour, with no text", () => {
    const { container } = render(<Glyph k="seek" />);
    const el = container.querySelector(".glyph")!;
    expect(el.tagName.toLowerCase()).toBe("svg");
    expect(el).toHaveAttribute("aria-hidden", "true");
    expect(el).toHaveAttribute("data-icon", "explore");
    expect(el).toHaveAttribute("viewBox", "0 0 24 24");
    expect(el.querySelectorAll("path").length).toBeGreaterThan(0);
    expect(el.textContent).toBe("");
    expect(el.getAttribute("style")).toBeNull();
  });

  it("gives a labelled glyph an accessible name and a title", () => {
    render(<Glyph k="key" label="Privacy" size="lg" />);
    expect(screen.getByText("Privacy")).toHaveClass("sr-only");
    expect(screen.getByTitle("Privacy")).toHaveClass("glyph-lg");
  });

  it("prefixes known statuses with an icon and shows an empty state with a faint icon", () => {
    const { container } = render(<><StatusTag status="pending" /><StatusTag status="odd_one" /><EmptyState /></>);
    expect(screen.getByText("pending").querySelector("svg.glyph")).toHaveAttribute("data-icon", "hourglass_empty");
    expect(screen.getByText("pending").textContent).toBe("pending");
    expect(screen.getByText("odd one").querySelector(".glyph")).toBeNull();
    expect(container.querySelector(".empty-glyph")?.getAttribute("data-icon")).toBe("inbox");
    expect(screen.getByText("Nothing here yet.")).toBeInTheDocument();
  });
});

describe("glyph contrast", () => {
  const css = readFileSync(path.resolve(import.meta.dirname, "../../app/globals.css"), "utf8");
  const hex = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
  const lum = (c: number[]) => {
    const [r, g, b] = c.map((v) => { const s = v / 255; return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4; });
    return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!;
  };
  const ratio = (a: number[], b: number[]) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x! + 0.05) / (y! + 0.05); };
  const pct = Number(/--glyph-dim: color-mix\(in srgb, var\(--text\) (\d+)%, var\(--bg\)\)/.exec(css)?.[1]);
  const themes = ['[data-theme="light"]', '[data-theme="dark"]', '[data-theme="sumi"]'].map((sel) => {
    const block = css.slice(css.indexOf(`:root${sel}`)).split("}")[0]!;
    const v = (name: string) => hex(new RegExp(`--${name}: (#[0-9a-f]{6})`).exec(block)![1]!);
    return { sel, bg: v("bg"), text: v("text"), muted: v("muted") };
  });

  it("keeps dim glyphs >= 3:1 and dim text >= 4.5:1 on every theme", () => {
    expect(pct).toBeGreaterThan(0);
    for (const t of themes) {
      const dim = t.text.map((c, i) => Math.round((c * pct + t.bg[i]! * (100 - pct)) / 100));
      expect(ratio(dim, t.bg), `${t.sel} glyph-dim`).toBeGreaterThanOrEqual(3);
      expect(ratio(t.muted, t.bg), `${t.sel} muted`).toBeGreaterThanOrEqual(4.5);
    }
  });
});
