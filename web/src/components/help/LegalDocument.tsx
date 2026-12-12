import type { LegalDoc } from "@/content/legal/types";
import { formatDay } from "@/lib/format";
import { Blocks } from "./RichText";
import { finalBlocks, finalText } from "./legalText";

const PENDING: Record<LegalDoc["slug"], string> = {
  terms: "These terms are being finalised before Agora opens.",
  privacy: "This policy is being finalised before Agora opens.",
  rules: "These rules are being finalised before Agora opens.",
};

/** A legal page. Until the lawyer's final text is in (docs/NEEDS_HUMAN.md), one calm notice says the document is
 * being finalised, and the "[TBD by lawyer: ...]" placeholders, kept in src/content/legal for the lawyer, are not
 * shown (M56). */
/** "#content" is the app's skip-link target, so a section with that id gets another anchor. */
const anchor = (id: string): string => (id === "content" ? "your-content" : id);

export function LegalDocument({ doc }: { doc: LegalDoc }) {
  const sections = doc.sections.map((s) => ({ ...s, body: finalBlocks(s.body) })).filter((s) => s.body.length > 0);
  return (
    <article className="stack legal-doc" aria-labelledby="legal-title">
      <p role="note" className="legal-pending">{PENDING[doc.slug]}</p>
      <h1 id="legal-title">{doc.title}</h1>
      <p className="small muted">Last updated <time dateTime={doc.updated}>{formatDay(doc.updated)}</time></p>
      <Blocks blocks={finalBlocks(doc.intro)} />
      <nav aria-label="Contents" className="card">
        <ol className="small" style={{ margin: 0 }}>
          {sections.map((s) => <li key={s.id}><a href={`#${anchor(s.id)}`}>{finalText(s.heading).replace(/^\d+\.\s*/, "")}</a></li>)}
        </ol>
      </nav>
      {sections.map((s) => (
        <section key={s.id} id={anchor(s.id)} aria-labelledby={`${anchor(s.id)}-h`} className="stack">
          <h2 id={`${anchor(s.id)}-h`}>{finalText(s.heading)}</h2>
          <Blocks blocks={s.body} level={3} />
        </section>
      ))}
    </article>
  );
}
