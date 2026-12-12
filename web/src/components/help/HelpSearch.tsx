"use client";
import Link from "next/link";
import { useId, useMemo, useState } from "react";
import { searchArticles } from "@/content/help";
import { releasedArticles, useModuleOn } from "./Released";
import { EmptyState } from "@/components/kit";

/** Search box over the help articles (all client-side; nothing is sent anywhere). */
export function HelpSearch() {
  const [q, setQ] = useState("");
  const id = useId();
  const isOn = useModuleOn();
  const articles = useMemo(() => releasedArticles(isOn), [isOn]);
  const results = useMemo(() => searchArticles(q, articles), [q, articles]);
  return (
    <section className="stack" aria-label="Help articles">
      <div className="field">
        <label htmlFor={id}>Search help</label>
        <input id={id} type="search" value={q} placeholder="Passkeys, blocking, deleting…"
          onChange={(e) => setQ(e.target.value)} autoComplete="off" />
      </div>
      <p className="small muted" role="status" aria-live="polite">
        {q.trim() ? `${results.length} ${results.length === 1 ? "article" : "articles"} found` : `${articles.length} articles`}
      </p>
      {results.length === 0 ? (
        <EmptyState compact glyph="search" title="No articles match" text="Try other words, or write to us."
          actions={[{ label: "Contact us", href: "/contact" }]} />
      ) : (
        <ul className="card help-list">
          {results.map((a) => (
            <li key={a.slug}>
              {/* M73: the title is the link (its name is the title alone), bold and not underlined (S9); its ::after
                  stretches over the row, so the whole row is the target. */}
              <div className="help-row press">
                <span className="help-row-text">
                  <h2 className="help-row-title"><Link href={`/help/${a.slug}`} className="help-row-link">{a.title}</Link></h2>
                  <span className="help-row-sum">{a.summary}</span>
                </span>
                <span className="help-row-chev" aria-hidden="true">›</span>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
