"use client";
import Link from "next/link";
import type { ReactNode } from "react";
import "@/styles/rooms.css";
import type { PaperDetails } from "@/lib/api/paperrooms";

/** What the last action said: an error, or a short confirmation. */
export function Said({ err, ok }: { err: string | null; ok?: string | null }) {
  if (err) return <p role="alert" className="alert alert-error">{err}</p>;
  return ok ? <p role="status" className="small muted">{ok}</p> : null;
}

/** "Doe, Roe and Poe · 2024" */
export function byline(authors: string[], year: number | null): string {
  const names = authors.length > 3 ? `${authors.slice(0, 3).join(", ")} and others` : authors.join(", ");
  return [names, year ? String(year) : ""].filter(Boolean).join(" · ");
}

export function PersonName({ id, name, me, link = true }: { id: string; name: string; me?: boolean; link?: boolean }) {
  return me ? <span>You</span> : link && id ? <Link href={`/profile/${encodeURIComponent(id)}`}>{name}</Link> : <span>{name}</span>;
}

export function PaperTitle({ title, url }: { title: string; url?: string }) {
  return url ? <a href={url} target="_blank" rel="noopener noreferrer">{title}</a> : <>{title}</>;
}

export function PlainList({ label, children }: { label: string; children: ReactNode }) {
  return <ul className="stack pr-list" aria-label={label}>{children}</ul>;
}

/** Fields for a paper Agora could not find. Read with `readDetails`. */
export function DetailsFields({ id, initial }: { id: string; initial?: Partial<PaperDetails> }) {
  return (
    <>
      <div className="field"><label htmlFor={`${id}-title`}>Title</label><input id={`${id}-title`} name="title" required minLength={3} maxLength={400} defaultValue={initial?.title} /></div>
      <div className="field"><label htmlFor={`${id}-authors`}>Authors</label><input id={`${id}-authors`} name="authors" defaultValue={initial?.authors?.join(", ")} aria-describedby={`${id}-ah`} />
        <span id={`${id}-ah`} className="hint">Separate names with commas.</span></div>
      <div className="pr-two">
        <div className="field"><label htmlFor={`${id}-year`}>Year</label><input id={`${id}-year`} name="year" type="number" min={1000} max={2200} defaultValue={initial?.year ?? undefined} /></div>
        <div className="field"><label htmlFor={`${id}-url`}>Link</label><input id={`${id}-url`} name="url" type="url" placeholder="https://" defaultValue={initial?.url} /></div>
      </div>
      <div className="field"><label htmlFor={`${id}-abstract`}>Abstract (optional)</label><textarea id={`${id}-abstract`} name="abstract" rows={4} maxLength={6000} defaultValue={initial?.abstract} /></div>
    </>
  );
}

export function readDetails(form: HTMLFormElement): PaperDetails {
  const fd = new FormData(form);
  const s = (k: string) => String(fd.get(k) ?? "").trim();
  return { title: s("title"), authors: s("authors").split(",").map((x) => x.trim()).filter(Boolean).slice(0, 50),
    year: s("year") ? Number(s("year")) : null, abstract: s("abstract"), url: s("url") };
}
