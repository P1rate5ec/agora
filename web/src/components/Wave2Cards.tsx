"use client";
import Link from "next/link";
import { tools, toItems } from "@/lib/api/tools";
import { rosetta } from "@/lib/api/rosetta";
import { useApi } from "@/lib/useApi";
import { Glyph } from "@/components/Glyph";

/** Accepted, visible assists shown on a profile (GET /assists/user/{id}). Renders nothing when there are none. */
export function ProfileAssists({ userId }: { userId: string }) {
  const s = useApi(() => tools.get(`/assists/user/${encodeURIComponent(userId)}`).then(toItems).catch(() => []), [userId]);
  if (!s.data?.length) return null;
  return (
    <section className="card" aria-label="Assists" style={{ marginTop: 16 }}>
      <h2 className="gh"><Glyph k="aid" />Assists</h2>
      <ul className="stack" style={{ margin: 0, paddingLeft: 18 }}>
        {s.data.map((a, i) => <li key={String(a.id ?? i)}>{String(a.text ?? "")}</li>)}
      </ul>
    </section>
  );
}

/** One report item as text (services rosetta: problem, explanation, paper{title, field}). */
export function bridgeText(it: { problem?: string; explanation?: string; paper?: { title?: string; field?: string } }): { head: string; detail: string } {
  const paper = it.paper ?? {};
  const where = [paper.field, paper.title ? `"${paper.title}"` : ""].filter(Boolean).join(": ");
  return { head: [it.problem, where].filter(Boolean).join(" → "), detail: it.explanation ?? "" };
}

/** Rosetta Blind Spot Report teaser for Home and onboarding (GET /rosetta/report). Members who have not allowed AI
 * features, or not agreed to the outside literature search, get a short note (the server writes nothing for them).
 * Hidden on error or when there is nothing to show. */
export function BlindSpotCard() {
  const s = useApi(() => rosetta.report().catch(() => null), []);
  const data = s.data;
  if (data?.needs_ai_opt_in || (data?.needs_search_consent && data.search_available)) {
    return (
      <section className="card" aria-label="Blind Spot Report" style={{ marginBottom: 16 }}>
        <h2>Your blind spots <span className="tag tag-ai">AI</span></h2>
        <p className="small muted">{data.needs_ai_opt_in
          ? "Ideas from other fields that already solve problems like yours. This reads your profile with AI, so it is off until you allow AI features."
          : "Ideas from other fields that already solve problems like yours. It needs your permission to search outside Agora."}</p>
        {data.needs_ai_opt_in
          ? <Link href="/settings/feed#ai-h" className="btn btn-sm">Turn on AI features</Link>
          : <Link href="/rosetta" className="btn btn-sm">See what is sent</Link>}
      </section>
    );
  }
  const items = (data?.items ?? []).map((it) => ({ key: it.key, ...bridgeText(it) })).filter((it) => it.head).slice(0, 3);
  if (!items.length) return null;
  return (
    <section className="card" aria-label="Blind Spot Report" style={{ marginBottom: 16 }}>
      <div className="spread">
        <h2 className="gh"><Glyph k="gap" />Your blind spots <span className="tag tag-ai">AI</span></h2>
        <Link href="/rosetta" className="small">Full report</Link>
      </div>
      <ul className="stack" style={{ margin: 0, paddingLeft: 18 }}>
        {items.map((it) => (
          <li key={it.key} style={{ overflowWrap: "anywhere" }}>{it.head}{it.detail && <><br /><span className="small muted">{it.detail}</span></>}</li>
        ))}
      </ul>
    </section>
  );
}
