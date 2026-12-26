"use client";
// Small pieces shared by the publishing screens.
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { ApiError } from "@/lib/api/http";
import { search, canSearch, type SearchResult } from "@/lib/api/search";
import { toast } from "@/components/kit";
import type { Review } from "@/lib/api/publishing";
import { formatDay } from "@/lib/format";
import { doiWords, RECOMMENDATION, STAGES } from "./words";

/** Capital first letter and a full stop: the server's reasons are written as fragments. */
export function sentence(text: string): string {
  const t = text.trim();
  return t ? t[0]!.toUpperCase() + t.slice(1) + (/[.!?]$/.test(t) ? "" : ".") : "Something went wrong. Try again.";
}
export const errorText = (e: unknown) => sentence(e instanceof Error ? e.message : "");
export const isMissing = (e: unknown) => e instanceof ApiError && e.status === 404;

/** A calendar day from the server ("2026-12-25"), not shifted by the reader's time zone. */
export const dayText = (d: string) => formatDay(d.length === 10 ? `${d}T12:00:00` : d);

/** Run one action at a time: `busy`, the last error as text, and a toast when it worked. */
export function useAct() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = useCallback(async (fn: () => Promise<unknown>, done?: string): Promise<boolean> => {
    setBusy(true);
    setError(null);
    try {
      await fn();
      if (done) toast({ message: done, tone: "success" });
      return true;
    } catch (e) {
      setError(errorText(e));
      return false;
    } finally {
      setBusy(false);
    }
  }, []);
  return { busy, error, run, setError };
}

export function Problem({ text }: { text: string | null | undefined }) {
  return text ? <p role="alert" className="alert alert-error">{text}</p> : null;
}

/** The five stages as an ordered list; done ones carry a check mark, the current one `aria-current`. */
export function StageBar({ at }: { at: number }) {
  return (
    <ol className="pub-stages" aria-label="Progress">
      {STAGES.map((s, i) => (
        <li key={s} aria-current={i === at ? "step" : undefined} data-state={i < at ? "done" : i === at ? "now" : "later"}>
          <span className="pub-stage-dot" aria-hidden="true">{i < at ? "✓" : i + 1}</span>
          <span>{s}<span className="sr-only">{i < at ? ", done" : i === at ? ", now" : ", later"}</span></span>
        </li>
      ))}
    </ol>
  );
}

/** A DOI as a link when it is real; a test one is shown as plain text with a warning, never as a link. */
export function Doi({ doi, isTest }: { doi: string | null; isTest: boolean }) {
  if (!doi) return null;
  if (isTest) return <span className="pub-doi">{doi} <span className="tag">test, leads nowhere</span></span>;
  // Archives without DOIs give their own identifier, such as arXiv:2701.01234.
  const arxiv = /^arxiv:\s*(.+)$/i.exec(doi);
  const href = arxiv ? `https://arxiv.org/abs/${encodeURI(arxiv[1]!)}` : /^10\.\d+\//.test(doi) ? `https://doi.org/${encodeURI(doi)}` : null;
  return href ? <a className="pub-doi" href={href} target="_blank" rel="noreferrer">{doi}</a> : <span className="pub-doi">{doi}</span>;
}

export function CopyHash({ value, label = "Fingerprint of this text" }: { value: string; label?: string }) {
  return (
    <span className="pub-hash">
      <code title={value}>{value.slice(0, 12)}…</code>
      <button type="button" className="btn btn-sm btn-ghost" onClick={async () => {
        try { await navigator.clipboard.writeText(value); toast("Copied"); } catch { toast({ message: "Could not copy", tone: "error" }); }
      }}>Copy<span className="sr-only"> {label}</span></button>
    </span>
  );
}

/** Find a member by name and choose them. Nobody types an id. `exclude`: people who cannot be chosen. */
export function PeopleSearch({ label, hint, exclude = [], choose, busy }: {
  label: string; hint?: string; exclude?: string[]; busy?: boolean; choose: (p: { id: string; name: string }) => ReactNode;
}) {
  const [q, setQ] = useState("");
  const [found, setFound] = useState<SearchResult[] | null>(null);
  const [note, setNote] = useState("");
  const turn = useRef(0);
  const text = q.trim();
  useEffect(() => {
    const me = ++turn.current;
    if (!canSearch(text)) return;
    const t = setTimeout(async () => {
      try {
        const r = await search.queryQuietly(text, "people", 8);
        if (turn.current !== me) return;
        setFound(r.results.filter((x) => x.type === "people"));
        setNote(r.unavailable.people ?? "");
      } catch (e) {
        if (turn.current === me) { setFound([]); setNote(errorText(e)); }
      }
    }, 300);
    return () => clearTimeout(t);
  }, [text]);
  const rows = canSearch(text) ? found?.filter((x) => !exclude.includes(x.id)) : null;
  return (
    <div className="stack">
      <div className="field">
        <label htmlFor="pub-people">{label}</label>
        <input id="pub-people" type="search" value={q} autoComplete="off" placeholder="Type a name" aria-describedby="pub-people-hint" onChange={(e) => setQ(e.target.value)} disabled={busy} />
        <p className="hint" id="pub-people-hint" role="status">{note || (rows ? (rows.length ? `${rows.length} found` : "Nobody by that name") : hint ?? "At least three letters.")}</p>
      </div>
      {!!rows?.length && (
        <ul className="pub-rows" aria-label="People found">
          {rows.map((x) => <li key={x.id}><span className="pub-row-main"><strong>{x.title}</strong></span>{choose({ id: x.id, name: x.title })}</li>)}
        </ul>
      )}
    </div>
  );
}

/** One review: who (or which alias), the verdict in words, the four parts, replies, and a slot for a reply form. */
export function ReviewCard({ review: r, children, headingLevel: H = "h3" }: { review: Review; children?: ReactNode; headingLevel?: "h2" | "h3" }) {
  const who = r.mine ? "Your review" : r.signed ? r.reviewer_name : r.reviewer_alias;
  return (
    <article className="card stack" id={`review-${r.id}`} aria-label={who ?? "Review"}>
      <div className="spread">
        <H className="pub-h">{who}</H>
        <span className="tag">{RECOMMENDATION[r.recommendation]}</span>
      </div>
      <p className="small muted">Round {r.round} · {dayText(r.date)} · {r.signed ? "signed" : r.mine ? "anonymous: the authors see “" + (r.reviewer_alias ?? "Reviewer") + "”" : "anonymous"}
        {r.doi ? <> · <Doi doi={r.doi} isTest={r.doi_status === "test"} /></> : r.doi_status !== "none" ? ` · ${doiWords(r.doi_status, false)}` : ""}</p>
      <ReviewText parts={r} />
      {r.responses.map((x) => (
        <div key={x.id} className="pub-reply"><p className="small muted">{x.author_name} answered, {dayText(x.date)}</p><p className="pub-plain">{x.text}</p></div>
      ))}
      {children}
    </article>
  );
}

export function ReviewText({ parts }: { parts: Pick<Review, "summary" | "strengths" | "weaknesses" | "comments"> }) {
  const rows = ([["Summary", parts.summary], ["Strengths", parts.strengths], ["Weaknesses", parts.weaknesses], ["Comments for the authors", parts.comments]] as const).filter(([, t]) => t.trim());
  return <>{rows.map(([k, t]) => <div key={k}><p className="pub-label">{k}</p><p className="pub-plain">{t}</p></div>)}</>;
}
