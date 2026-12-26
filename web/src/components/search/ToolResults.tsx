"use client";
import Link from "next/link";
import { FEATURES } from "@/lib/features";
import { GROUP_GLYPHS, ROUTE_GLYPHS } from "@/lib/glyphs";
import { MAIN_NAV } from "@/lib/nav";
import { isEnabled, type FeatureSet } from "@/lib/release";
import type { GlyphName } from "@/lib/glyphs";
import { SectionHeading } from "@/components/kit";
import { Glyph } from "@/components/Glyph";
import { Highlight } from "./Highlight";

export interface ToolHit { href: string; label: string; text: string; glyph: GlyphName }
const MAX = 5;

/** Tools of Agora whose name or description holds the words, names first. Only what this member may use
 * (GET /v1/features): a switched-off tool is never found. */
export function findTools(q: string, set: FeatureSet | undefined): ToolHit[] {
  const want = q.trim().toLowerCase();
  if (want.length < 3) return [];
  const all: ToolHit[] = [
    ...MAIN_NAV.filter((n) => n.tier === "secondary" && n.module && isEnabled(set, n.module)).map((n) => ({
      href: n.href, label: n.label, text: n.description ?? "", glyph: ROUTE_GLYPHS[n.href] ?? ("tool" as GlyphName) })),
    ...FEATURES.filter((f) => isEnabled(set, f.module)).map((f) => ({
      href: `/${f.slug}`, label: f.label, text: f.description, glyph: ROUTE_GLYPHS[`/${f.slug}`] ?? GROUP_GLYPHS[f.group] ?? ("tool" as GlyphName) })),
  ];
  const named = all.filter((t) => t.label.toLowerCase().includes(want));
  const described = all.filter((t) => !named.includes(t) && t.text.toLowerCase().includes(want));
  return [...named, ...described].slice(0, MAX);
}

export function ToolResults({ hits, query }: { hits: ToolHit[]; query: string }) {
  if (!hits.length) return null;
  return (
    <section className="sr-section" aria-labelledby="search-sec-tools">
      <SectionHeading glyph="tool" id="search-sec-tools">Tools</SectionHeading>
      <ul className="sr-list" aria-label="Tools">
        {hits.map((t) => (
          <li key={t.href} className="sr-row">
            <span className="sr-icon" aria-hidden="true"><Glyph k={t.glyph} /></span>
            <div className="sr-body">
              <div className="sr-title"><Link href={t.href}><Highlight text={t.label} query={query} /></Link></div>
              {t.text && <p className="sr-snippet"><Highlight text={t.text} query={query} /></p>}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
