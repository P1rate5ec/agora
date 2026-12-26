"use client";
import Link from "next/link";
import { useMemo, useState } from "react";
import { FEATURES, NAV_GROUPS, type Feature } from "@/lib/features";
import { GROUP_GLYPHS, ROUTE_GLYPHS } from "@/lib/glyphs";
import { PageHeader } from "@/components/ui";
import { Glyph } from "@/components/Glyph";
import { Chips, EmptyState, ErrorState, SectionHeading, Skeleton } from "@/components/kit";
import { useFeatures } from "@/lib/useFeatures";
import { useHiddenTools } from "@/lib/hiddenTools";
import { benefitOf, useNewTools } from "@/lib/newTools";
import { channelOf, isEnabled, releaseLabel, type FeatureSet } from "@/lib/release";
import { TOOL_INTROS } from "@/lib/toolIntros";
import "@/styles/tools.css";

/** A short list needs no search box, and groups only help once there is something to sort. */
const SEARCH_FROM = 5;
const GROUPS_FROM = 9;
const ALL = "All";

/** The tools this member may use (GET /v1/features) with one line each on what they are good for. It has to look right
 * with one tool and with sixty: a few are shown as plain cards; more get a search, group filters and group headings. */
export default function AllTools() {
  const [q, setQ] = useState("");
  const [group, setGroup] = useState<string>(ALL);
  const features = useFeatures();
  const hidden = useHiddenTools();
  const { fresh } = useNewTools(features.data);
  const isNew = useMemo(() => new Set(fresh.map((t) => t.slug)), [fresh]);
  const on = FEATURES.filter((f) => isEnabled(features.data, f.module) && !hidden?.includes(`/${f.slug}`));
  const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const found = on.filter((f) => {
    const text = `${f.label} ${f.group} ${f.description} ${Object.values(TOOL_INTROS[f.slug] ?? {}).join(" ")}`.toLowerCase();
    return words.every((w) => text.includes(w));
  });
  const grouped = on.length >= GROUPS_FROM;
  const groups = NAV_GROUPS.filter((g) => on.some((f) => f.group === g));
  const shown = grouped && group !== ALL && !words.length ? found.filter((f) => f.group === group) : found;
  const newest = grouped && !words.length && group === ALL ? fresh.flatMap((t) => on.filter((f) => f.slug === t.slug)) : [];
  const list = (items: Feature[], label: string) => (
    <ul className="tools-list" aria-label={label}>
      {items.map((f) => <ToolRow key={f.slug} f={f} set={features.data} isNew={isNew.has(f.slug)} />)}
    </ul>
  );
  return (
    <>
      <PageHeader title="Tools" subtitle="Extra things you can do in Agora. We add new ones over time." />
      {features.error && !features.data ? <ErrorState message={features.error} onRetry={features.reload} />
        : !features.data ? <Skeleton variant="row" count={4} />
        : on.length === 0 ? <EmptyState glyph="tool" title="No tools yet" text="New tools appear here as soon as they are ready." actions={[{ label: "Go to Home", href: "/home" }]} />
        : (
          <>
            {on.length >= SEARCH_FROM && (
              <div className="tools-find">
                <label htmlFor="tool-search" className="sr-only">Search tools</label>
                <Glyph k="search" />
                <input id="tool-search" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="What do you need to do?" autoComplete="off" />
              </div>
            )}
            {grouped && !words.length && (
              <Chips label="Kind of tool" value={group} onChange={setGroup}
                items={[ALL, ...groups].map((g) => ({ id: g, label: g, count: g === ALL ? on.length : on.filter((f) => f.group === g).length }))} />
            )}
            <p className="sr-only" role="status">{words.length ? `${found.length} ${found.length === 1 ? "tool" : "tools"} found` : ""}</p>
            {newest.length > 0 && <section className="tools-section"><SectionHeading glyph="new">New</SectionHeading>{list(newest, "New")}</section>}
            {shown.length === 0 ? <EmptyState glyph="search" title="No tool matches" text="Try another word, for example what you want to end up with." actions={[{ label: "Show all tools", onClick: () => setQ("") }]} />
              : !grouped || words.length ? list(shown, "Tools")
              : groups.filter((g) => shown.some((f) => f.group === g)).map((g) => (
                <section key={g} className="tools-section">
                  <SectionHeading glyph={GROUP_GLYPHS[g]}>{g}</SectionHeading>
                  {list(shown.filter((f) => f.group === g), g)}
                </section>
              ))}
          </>
        )}
    </>
  );
}

function ToolRow({ f, set, isNew }: { f: Feature; set: FeatureSet | undefined; isNew: boolean }) {
  const stage = releaseLabel(channelOf(set, f.module));
  return (
    <li>
      <Link href={`/${f.slug}`} className="tool-row press-row">
        <span className="tool-icon"><Glyph k={ROUTE_GLYPHS[`/${f.slug}`] ?? GROUP_GLYPHS[f.group] ?? "tool"} size="lg" /></span>
        <span className="tool-text">
          <span className="tool-name">{f.label}{isNew && <span className="tag tag-new-tool">New</span>}
            {stage && <span className="tag tag-stage" data-stage={stage.toLowerCase()}>{stage}</span>}</span>
          <span className="tool-line">{benefitOf(f.slug) || f.description}</span>
        </span>
      </Link>
    </li>
  );
}
