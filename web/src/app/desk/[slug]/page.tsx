import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { AnswerText } from "@/components/frontdesk/AnswerText";
import { authorsOf } from "@/components/frontdesk/words";
import { PublicPage } from "@/components/help/PublicPage";
import { envConfig } from "@/lib/config";
import { deskOwner, MOCK_DESK, publicDeskPath, type PublicDesk } from "@/lib/api/frontdesk";
import { indexingOn } from "@/lib/seo";
import { AskDesk } from "./AskDesk";
import { ReportDesk } from "./ReportDesk";

/** PUBLIC Front Desk page: rendered on the server, no sign-in needed. The desk is read again after a minute at most, so
 * a desk that is closed, taken down or edited does not linger. */
const FRESH_SECONDS = 60;

async function load(slug: string): Promise<PublicDesk | null> {
  const cfg = envConfig({
    NEXT_PUBLIC_API_URL: process.env.NEXT_PUBLIC_API_URL,
    NEXT_PUBLIC_API_MOCK: process.env.NEXT_PUBLIC_API_MOCK,
  });
  if (cfg.mock) return slug === MOCK_DESK.slug ? MOCK_DESK : null;
  const res = await fetch(`${cfg.apiUrl}/v1${publicDeskPath(slug)}`, { next: { revalidate: FRESH_SECONDS } });
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`desk page: ${res.status}`);  // the error page offers a retry; "not found" would be untrue
  return (await res.json()) as PublicDesk;
}

export async function generateMetadata({ params }: { params: Promise<{ slug: string }> }): Promise<Metadata> {
  const d = await load((await params).slug).catch(() => null);
  if (!d) return { title: "Desk · Agora", robots: { index: false } };
  // Listed by search engines only where the operator turned that on (src/lib/seo.ts).
  return { title: `${d.title} · Front Desk · Agora`, description: d.abstract?.slice(0, 200) || undefined, robots: indexingOn() ? { index: true, follow: true } : { index: false, follow: false } };
}

const httpUrl = (u: string | null | undefined): string | null => (u && /^https?:\/\//i.test(u) ? u : null);

export default async function PublicDeskPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const d = await load(slug);
  if (!d) notFound();
  const owner = deskOwner(d);
  const authors = authorsOf(d);
  const paper = d.doi ? `https://doi.org/${d.doi}` : d.arxiv_id ? `https://arxiv.org/abs/${d.arxiv_id}` : httpUrl(d.url);
  const jsonLd = { "@context": "https://schema.org", "@type": "ScholarlyArticle", headline: d.title, author: authors, datePublished: d.year ? String(d.year) : undefined, identifier: d.doi ?? undefined };
  return (
    <PublicPage label="Front Desk">
      <div className="desk-page stack">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, "\\u003c") }} />
      <header className="stack">
        <h1>{d.title}</h1>
        <p className="muted">{authors}{d.year ? ` · ${d.year}` : ""}{paper && <> · <a href={paper} rel="noopener noreferrer">Read the paper</a></>}</p>
        {owner.name && <p className="small">{owner.name} answers here{owner.verified ? <> <span className="tag">Verified author</span></> : "."}</p>}
      </header>
      {d.away && <p className="notice fd-text">{d.away_message || "The author is away right now. You can still ask; your question will wait."}</p>}
      {d.accepting_questions !== false && <AskDesk slug={d.slug} ai={Boolean(d.ai_answers)} allowVisitors={d.allow_anonymous !== false} away={Boolean(d.away)} />}
      <section className="stack" aria-labelledby="desk-answers">
        <h2 id="desk-answers">Questions and answers</h2>
        {!d.top_questions?.length ? <p className="muted">Nothing here yet. Yours could be the first.</p> : d.top_questions.map((q) => (
          <article key={q.id} className="card stack" aria-label={q.question}>
            <h3 className="fd-text">{q.question}</h3>
            <AnswerText answer={q.answer} label={q.label} by={q.answered_by} />
            <div><ReportDesk slug={d.slug} questionId={q.id} label={`Report the answer to: ${q.question}`} /></div>
          </article>
        ))}
      </section>
      {d.abstract && <section className="stack" aria-labelledby="desk-abstract"><h2 id="desk-abstract">Abstract</h2><p className="fd-text">{d.abstract}</p></section>}
      <footer className="stack">
        {d.join && <p className="small muted">{d.join.message} <Link href="/signin">Join Agora</Link></p>}
        <div><ReportDesk slug={d.slug} label="Report this page" /></div>
      </footer>
      </div>
    </PublicPage>
  );
}
