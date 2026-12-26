import type { AskResult } from "@/lib/api/frontdesk";
import "@/styles/desks.css";

/** An answer with who wrote it (AI is always named) and what it was based on. */
export function AnswerText({ answer, label, by, citations = [] }: { answer: string | null; label: string; by: string | null; citations?: AskResult["citations"] }) {
  const ai = by === "desk" || by === "approved" || by === "assisted";
  return (
    <div className="stack fd-answer">
      <p className="fd-text">{answer}</p>
      <p className="small">{ai && <span className="tag tag-ai">AI</span>} <span className="muted">{label}</span></p>
      {citations.length > 0 && (
        <details className="small">
          <summary>Based on {citations.length === 1 ? "1 source" : `${citations.length} sources`}</summary>
          <ul className="fd-sources">
            {citations.map((c) => <li key={c.ref}><strong>[{c.ref}] {c.title}</strong>{c.excerpt && <p className="fd-text muted">{c.excerpt}</p>}</li>)}
          </ul>
        </details>
      )}
    </div>
  );
}
