"use client";
// "What's new" on Home: shown once when a tool was switched on since this member was last here (lib/newTools.ts).
import Link from "next/link";
import { Glyph } from "@/components/Glyph";
import { IconButton } from "@/components/kit";
import { ROUTE_GLYPHS } from "@/lib/glyphs";
import { benefitOf, markTold, useNewTools } from "@/lib/newTools";
import { useFeatures } from "@/lib/useFeatures";

const SHOWN = 3;

export function WhatsNew() {
  const features = useFeatures();
  const { untold } = useNewTools(features.data);
  if (!untold.length) return null;
  const done = () => markTold(untold.map((t) => t.slug));
  const more = untold.length - SHOWN;
  return (
    <section className="whats-new" aria-labelledby="whats-new-h">
      <div className="whats-new-head">
        <h2 id="whats-new-h">New in Agora</h2>
        <IconButton icon="×" label="Close what's new" onClick={done} />
      </div>
      <ul>
        {untold.slice(0, SHOWN).map((t) => (
          <li key={t.slug}>
            <Link href={`/${t.slug}`} onClick={done} className="whats-new-row">
              <Glyph k={ROUTE_GLYPHS[`/${t.slug}`] ?? "tool"} size="lg" />
              <span><strong>{t.label}</strong><span>{benefitOf(t.slug)}</span></span>
              <span aria-hidden="true" className="whats-new-go">›</span>
            </Link>
          </li>
        ))}
      </ul>
      {more > 0 && <p className="whats-new-more"><Link href="/tools" onClick={done}>See {more} more in Tools</Link></p>}
    </section>
  );
}
