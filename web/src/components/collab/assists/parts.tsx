"use client";
import { useId } from "react";
import { Select } from "@/components/kit/Select";
import { PICKABLE, linkHref, type Limits } from "./api";

export function LinkOut({ link }: { link: string | null }) {
  const href = linkHref(link);
  if (!href) return null;
  return <a href={href} target="_blank" rel="noopener noreferrer nofollow" className="small" style={{ overflowWrap: "anywhere" }}>{link}</a>;
}

/** Member text: shown as written, never as markup, and long words wrap. */
export function Words({ text }: { text: string }) {
  return <p style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere", margin: 0 }}>{text}</p>;
}

export interface Draft { text: string; kind: string; link: string }

export function lengthNote(n: number, limits: Pick<Limits, "min_text" | "max_text">): { note: string; ok: boolean } {
  if (n < limits.min_text) return { ok: false, note: `${limits.min_text - n} more characters needed` };
  if (n > limits.max_text) return { ok: false, note: `${n - limits.max_text} characters too many` };
  return { ok: true, note: `${n} of ${limits.max_text} characters` };
}

/** The words, what they were about and a link: shared by writing and correcting. */
export function DraftFields({ draft, onChange, limits }: {
  draft: Draft; onChange: (d: Draft) => void; limits: Pick<Limits, "min_text" | "max_text">;
}) {
  const id = useId();
  const { note } = lengthNote(draft.text.trim().length, limits);
  const badLink = !!draft.link.trim() && !linkHref(draft.link.trim());
  const kinds = PICKABLE.some((k) => k.value === draft.kind) ? PICKABLE : [...PICKABLE, { value: draft.kind, label: "As it was" }];
  return (
    <>
      <div className="field">
        <label htmlFor={`${id}-t`}>What they did, and what it unblocked</label>
        <p className="hint" id={`${id}-h`} style={{ margin: 0 }}>
          Name the thing they did (&ldquo;found the wrong variance in my power analysis&rdquo;) and what you could do
          afterwards (&ldquo;so I could resubmit the grant&rdquo;). Leave out anything they or others would not want public.
        </p>
        <textarea id={`${id}-t`} rows={5} value={draft.text} aria-describedby={`${id}-h ${id}-n`}
          onChange={(ev) => onChange({ ...draft, text: ev.target.value })} />
        <p className="hint" id={`${id}-n`} role="status" style={{ margin: 0 }}>{note}</p>
      </div>
      <div className="field">
        <label htmlFor={`${id}-k`}>What it was for</label>
        <Select id={`${id}-k`} value={draft.kind} onChange={(kind) => onChange({ ...draft, kind })} options={kinds} />
      </div>
      <div className="field">
        <label htmlFor={`${id}-l`}>Link (optional)</label>
        <input id={`${id}-l`} type="text" inputMode="url" value={draft.link} aria-invalid={badLink}
          aria-describedby={`${id}-lh`} onChange={(ev) => onChange({ ...draft, link: ev.target.value })} />
        <p className="hint" id={`${id}-lh`} style={{ margin: 0 }}>
          {badLink ? "That is not a web address (https://…) or a DOI (10.…/…)." : "A web address or a DOI."}
        </p>
      </div>
    </>
  );
}
