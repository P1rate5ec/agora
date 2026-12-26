import type { PublicPaper } from "@/lib/api/publishing";
import { Reader } from "./Reader";
import { doiWords, RECOMMENDATION } from "./words";
import { ReportContent } from "@/components/ReportContent";

const LICENSE_URL: Record<string, string> = {
  "CC-BY-4.0": "https://creativecommons.org/licenses/by/4.0/", "CC-BY-SA-4.0": "https://creativecommons.org/licenses/by-sa/4.0/",
  "CC-BY-NC-4.0": "https://creativecommons.org/licenses/by-nc/4.0/", "CC0-1.0": "https://creativecommons.org/publicdomain/zero/1.0/",
};
const day = (d: string) => new Date(`${d}T12:00:00Z`).toLocaleDateString("en-CA", { year: "numeric", month: "long", day: "numeric", timeZone: "UTC" });

function Identifier({ doi, isTest }: { doi: string; isTest: boolean }) {
  if (isTest) return <>{doi} (test identifier, it leads nowhere)</>;
  const arxiv = /^arxiv:\s*(.+)$/i.exec(doi);
  const href = arxiv ? `https://arxiv.org/abs/${encodeURI(arxiv[1]!)}` : /^10\.\d+\//.test(doi) ? `https://doi.org/${encodeURI(doi)}` : null;
  return href ? <a href={href}>{doi}</a> : <>{doi}</>;
}

/** The public record of a paper: text, versions, open reviews with the authors' answers, journal articles. */
export function PublicPaperView({ p }: { p: PublicPaper }) {
  const earlier = p.authors.filter((a) => a.earlier_only).map((a) => a.name);
  const jsonLd = { "@context": "https://schema.org", "@type": "ScholarlyArticle", headline: p.title, author: p.authors.filter((a) => !a.earlier_only).map((a) => ({ "@type": "Person", name: a.name })),
    datePublished: p.versions[0]?.date, identifier: p.is_test ? undefined : p.doi, license: LICENSE_URL[p.license], abstract: p.abstract };
  return (
    <>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, "\\u003c") }} />
      <header className="stack">
        <h1>{p.title}</h1>
        <p className="muted" style={{ margin: 0 }}>{p.authors.filter((a) => !a.earlier_only).map((a) => a.name).join(", ")}</p>
        {earlier.length > 0 && <p className="small muted" style={{ margin: 0 }}>Also an author of an earlier version: {earlier.join(", ")}</p>}
        {p.withdrawn && <p className="alert alert-error" role="note"><strong>The authors withdrew this paper.</strong> {p.withdrawn_reason}</p>}
        <dl className="kv">
          <div><dt>Identifier</dt><dd className="pub-doi"><Identifier doi={p.doi} isTest={p.is_test} /></dd></div>
          {p.content !== null && <div><dt>Licence</dt><dd>{LICENSE_URL[p.license] ? <a href={LICENSE_URL[p.license]}>{p.license}</a> : p.license}</dd></div>}
          <div><dt>Versions</dt><dd>{p.versions.map((v) => <div key={v.number}>Version {v.number}, {day(v.date)}: <Identifier doi={v.doi} isTest={v.is_test} /></div>)}</dd></div>
          {p.funding.length > 0 && <div><dt>Funding</dt><dd>{p.funding.join("; ")}</dd></div>}
        </dl>
      </header>
      {p.articles.map((a) => (
        <section key={a.id} id={`article-${a.id}`} className="card stack" aria-label={`Published in ${a.journal}`}>
          <h2 className="pub-h">Published in {a.journal}</h2>
          <p className="small muted">{a.date ? day(a.date) : ""}{a.issn ? ` · ISSN ${a.issn}` : ""} · {a.doi ? <Identifier doi={a.doi} isTest={a.is_test} /> : doiWords(a.doi_status, false)}</p>
        </section>
      ))}
      {p.abstract && <section className="card" aria-label="Abstract"><h2 className="pub-h">Abstract</h2><p className="pub-plain">{p.abstract}</p></section>}
      <div>{p.content !== null ? <Reader content={p.content} format={p.format} top={2} /> : !p.withdrawn && <p>The text is at the archive that holds it: <Identifier doi={p.doi} isTest={p.is_test} /></p>}</div>
      {p.references.length > 0 && <section aria-label="References"><h2 className="pub-h">References</h2><ol>{p.references.map((r, i) => <li key={i} className="pub-plain">{r}</li>)}</ol></section>}
      <section className="stack" aria-label="Open reviews">
        <h2 className="pub-h">Open reviews</h2>
        {p.reviews.length === 0 && <p className="muted">No finished review round yet.</p>}
        {p.reviews.map((r) => (
          <article key={r.id} id={`review-${r.id}`} className="card stack">
            <div className="spread"><h3 className="pub-h">{r.reviewer}</h3><span className="tag">{RECOMMENDATION[r.recommendation]}</span></div>
            <p className="small muted">Round {r.round}, {day(r.date)}{r.signed ? "" : ", anonymous"} · {r.doi ? <Identifier doi={r.doi} isTest={r.is_test} /> : doiWords(r.doi_status, false)}</p>
            {([["Summary", r.summary], ["Strengths", r.strengths], ["Weaknesses", r.weaknesses], ["Comments", r.comments]] as const).filter(([, t]) => t.trim()).map(([k, t]) => <div key={k}><p className="pub-label">{k}</p><p className="pub-plain">{t}</p></div>)}
            {r.responses.map((x, i) => <div key={i} className="pub-reply"><p className="small muted">{x.author_name} answered, {day(x.date)}</p><p className="pub-plain">{x.text}</p></div>)}
          </article>
        ))}
      </section>
      <div><ReportContent parts={[{ surface: "publishing:manuscript", id: p.id, what: "this paper" }, ...p.reviews.map((r) => ({ surface: "publishing:review", id: r.id, what: `the review by ${r.reviewer}` }))]} /></div>
      <p className="notice" role="note">{p.statement}</p>
    </>
  );
}
