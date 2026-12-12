"use client";
import Link from "next/link";
import { useState, type CSSProperties, type PointerEvent as RPointerEvent } from "react";
import type { Suggestion } from "@/lib/api/matching";
import { Avatar, useDragDismiss } from "@/components/kit";
import { Glyph } from "./Glyph";
import { ConnectSheet } from "./ConnectSheet";

export type LeaveDir = "left" | "right" | "up";
const SWIPE_AT = 96;

/** One research-match suggestion: who they are, why you match (the hero line), and Connect / Save / Skip.
 * With `swipe` (the phone card stack) the card follows a finger: right saves, left skips. The same actions are always
 * buttons, so mouse, keyboard and screen reader users never need the gesture. Shows only what the API returned. */
export function SuggestionCard({ s, onSave, onSkip, onConnect, swipe = false, leaving = null, behind = false }: {
  s: Suggestion;
  onSave: (s: Suggestion) => void;
  onSkip: (s: Suggestion) => void;
  onConnect: (s: Suggestion, note: string) => void;
  swipe?: boolean;
  leaving?: LeaveDir | null;
  /** A card waiting under the top one in the stack: shown, but not reachable until it comes to the front. */
  behind?: boolean;
}) {
  const [composing, setComposing] = useState(false);
  // Where the finger let go: the fly-out starts there instead of snapping back first.
  const [from, setFrom] = useState(0);
  const skip = useDragDismiss({ direction: "left", onDismiss: () => { setFrom(-skip.offset); onSkip(s); }, threshold: SWIPE_AT, disabled: !swipe || !!leaving || composing });
  const save = useDragDismiss({ direction: "right", onDismiss: () => { setFrom(save.offset); onSave(s); }, threshold: SWIPE_AT, disabled: !swipe || !!leaving || composing });
  const dx = save.offset - skip.offset;
  const both = (k: "onPointerDown" | "onPointerMove" | "onPointerUp" | "onPointerCancel") =>
    (e: RPointerEvent<HTMLElement>) => { skip.handlers[k](e); save.handlers[k](e); };
  const handlers = swipe ? {
    onPointerDown: both("onPointerDown"), onPointerMove: both("onPointerMove"),
    onPointerUp: both("onPointerUp"), onPointerCancel: both("onPointerCancel"),
  } : {};
  const style: CSSProperties = dx
    ? { transform: `translateX(${dx}px) rotate(${dx / 24}deg)`, transition: "none" }
    : leaving ? { ["--dc-from" as string]: `${from}px` } : {};
  const hint = Math.min(1, Math.abs(dx) / SWIPE_AT);
  const nameId = `sg-${s.user_id}`;

  return (
    <article className={`dc-card${swipe ? " is-swipe" : ""}${leaving ? ` dc-leave-${leaving}` : ""}${behind ? " is-behind" : ""}`}
      aria-labelledby={nameId} style={style} inert={behind || undefined} aria-hidden={behind || undefined} {...handlers}>
      {swipe && (
        <>
          <span className="dc-swipe-hint is-save" aria-hidden="true" style={{ opacity: dx > 0 ? hint : 0 }}><Glyph k="shelf" />Save</span>
          <span className="dc-swipe-hint is-skip" aria-hidden="true" style={{ opacity: dx < 0 ? hint : 0 }}>Skip<Glyph k="forget" /></span>
        </>
      )}
      <header className="dc-head">
        <Avatar name={s.display_name} userId={s.user_id} size="lg" ring={s.cross_field} />
        <div className="dc-who">
          <h3 id={nameId} className="dc-name">
            <Link href={`/profile/${encodeURIComponent(s.user_id)}`} draggable={false}>{s.display_name}</Link>
          </h3>
          {s.headline && <p className="dc-headline">{s.headline}</p>}
        </div>
      </header>
      <p className="dc-why"><span className="dc-why-label">Why you match<span className="sr-only">: </span></span>{s.why}</p>
      {(s.fields.length > 0 || s.cross_field) && (
        <div className="dc-meta">
          {s.cross_field && <span className="tag tag-accent dc-badge"><Glyph k="bridge" size="sm" />Cross-field</span>}
          {s.fields.length > 0 && (
            <ul className="dc-chips" aria-label="Fields">
              {s.fields.map((f) => <li key={f} className="tag">{f}</li>)}
            </ul>
          )}
        </div>
      )}
      <div className="dc-acts">
        <button type="button" className="dc-act" onClick={() => onSkip(s)} aria-label="Skip" title={`Skip ${s.display_name}`}>
          <Glyph k="forget" /><span aria-hidden="true">Skip</span>
        </button>
        <button type="button" className="btn btn-primary dc-connect-btn" onClick={() => setComposing(true)}>Connect</button>
        <button type="button" className="dc-act" onClick={() => onSave(s)} aria-label="Save" title={`Save ${s.display_name} for later`}>
          <Glyph k="shelf" /><span aria-hidden="true">Save</span>
        </button>
      </div>
      <ConnectSheet open={composing} name={s.display_name} userId={s.user_id} onClose={() => setComposing(false)}
        onSend={(note) => { setComposing(false); onConnect(s, note); }} />
    </article>
  );
}
