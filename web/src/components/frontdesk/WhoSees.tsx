"use client";
import { useId } from "react";
import { Glyph } from "@/components/Glyph";
import "@/styles/desks.css";

/** The line that says who sees a note. Always words and an icon, never colour alone. */
export function WhoSees({ quotable }: { quotable: boolean }) {
  return <span className="fd-who"><Glyph k={quotable ? "view" : "private"} size="sm" />{quotable ? "Readers may see this" : "Private: only this desk's people"}</span>;
}

/** The choice between a private note and one readers may see. */
export function WhoSeesChoice({ quotable, onChange, ai }: { quotable: boolean; onChange: (v: boolean) => void; ai: boolean }) {
  const name = useId();
  return (
    <fieldset className="fd-choice">
      <legend className="lbl lbl-ink">Who may see it?</legend>
      <label>
        <input type="radio" name={name} checked={!quotable} onChange={() => onChange(false)} />
        <span><strong>Private</strong><br /><span className="small muted">Only you and your helpers. Never shown to a reader, and never used in an automatic answer.</span></span>
      </label>
      <label>
        <input type="radio" name={name} checked={quotable} onChange={() => onChange(true)} />
        <span><strong>Readers may see it</strong><br /><span className="small muted">{ai ? "The AI may answer from it and show readers its words." : "If you turn on AI answers, it may answer from this note and show readers its words."}</span></span>
      </label>
    </fieldset>
  );
}
