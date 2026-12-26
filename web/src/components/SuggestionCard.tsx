"use client";
import Link from "next/link";
import { useState, type CSSProperties } from "react";
import type { Suggestion } from "@/lib/api/matching";
import { Avatar, useDragDismiss } from "@/components/kit";
import { Glyph } from "./Glyph";
import { ConnectSheet } from "./ConnectSheet";

export type LeaveDir = "left" | "right" | "up";
const SWIPE_AT = 96;

/** One research-match suggestion: who they are, why you match (the hero line), and Connect / Save / Skip.
 * With `swipe` (the phone card stack) the card follows a finger. The gesture maps to the primary action, like the
 * buttons: right = Connect, which always opens the note sheet first (the card springs back; nothing is sent without
 * the member pressing Send), left = Skip. Save stays a button. Every action is a button too, so mouse, keyboard and
 * screen reader users never need the gesture. Shows only what the API returned (never the match score). */
export function SuggestionCard({ s, onSave, onSkip, onConnect, swipe = false, leaving = null, behind = false, featured = false, back = false }: {
  s: Suggestion;
  onSave: (s: Suggestion) => void;
  onSkip: (s: Suggestion) => void;
  onConnect: (s: Suggestion, note: string, proposedTime?: string) => void;
  swipe?: boolean;
  leaving?: LeaveDir | null;
  /** A card waiting under the top one in the stack: shown, but not reachable until it comes to the front. */
  behind?: boolean;
  /** This person is also this week's Collision of the Week: a badge says so (the weekly card does not repeat them). */
  featured?: boolean;
  /** Just brought back by Undo: settles in with a short scale and fade. */
  back?: boolean;
}) {
  const [composing, setComposing] = useState(false);
  // Where the finger let go: the fly-out starts there instead of snapping back first.
  const [from, setFrom] = useState(0);
  // One hook follows the finger both ways: right opens Connect (the card springs back under the sheet), left skips.
  const drag = useDragDismiss({
    direction: "horizontal", threshold: SWIPE_AT, disabled: !swipe || !!leaving || composing,
    onDismiss: (side) => { if (side === "right") { setComposing(true); return; } setFrom(drag.offset); onSkip(s); },
  });
  const dx = drag.offset;
  const handlers = swipe ? drag.handlers : {};
  const style: CSSProperties = dx
    ? { transform: `translateX(${dx}px) rotate(${dx / 24}deg)`, transition: "none" }
    : leaving ? { ["--dc-from" as string]: `${from}px` } : {};
  const hint = Math.min(1, Math.abs(dx) / SWIPE_AT);
  const nameId = `sg-${s.user_id}`;

  return (
    <article className={`dc-card${swipe ? " is-swipe" : ""}${leaving ? ` dc-leave-${leaving}` : ""}${behind ? " is-behind" : ""}${back && !leaving ? " dc-back" : ""}`}
      aria-labelledby={nameId} style={style} inert={behind || undefined} aria-hidden={behind || undefined} {...handlers}>
      {swipe && (
        <>
          <span className="dc-swipe-hint is-connect" aria-hidden="true" style={{ opacity: dx > 0 ? hint : 0 }}><Glyph k="bond" />Connect</span>
          <span className="dc-swipe-hint is-skip" aria-hidden="true" style={{ opacity: dx < 0 ? hint : 0 }}>Skip</span>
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
      {s.evidence && s.evidence.length > 0 && (
        <ul className="dc-evidence" aria-label="What this is based on">
          {s.evidence.map((e) => <li key={e.kind} className={`dc-evidence-item is-${e.kind}`}>{e.text}</li>)}
        </ul>
      )}
      {(s.fields.length > 0 || s.cross_field || featured) && (
        <div className="dc-meta">
          {featured && <span className="tag dc-badge dc-badge-week"><Glyph k="bridge" size="sm" />Collision of the week</span>}
          {s.cross_field && <span className="tag tag-accent dc-badge">{!featured && <Glyph k="bridge" size="sm" />}Cross-field</span>}
          {s.fields.length > 0 && (
            <ul className="dc-chips" aria-label="Fields">
              {s.fields.map((f) => <li key={f} className="tag">{f}</li>)}
            </ul>
          )}
        </div>
      )}
      <div className="dc-acts">
        <button type="button" className="dc-act press" onClick={() => onSkip(s)} title={`Skip ${s.display_name}`}>
          <span className="dc-act-x" aria-hidden="true">×</span><span>Skip</span>
        </button>
        <button type="button" className="btn btn-primary dc-connect-btn" onClick={() => setComposing(true)}>Connect</button>
        <button type="button" className="dc-act press" onClick={() => onSave(s)} title={`Save ${s.display_name} for later`}>
          <Glyph k="shelf" /><span>Save</span>
        </button>
      </div>
      <ConnectSheet open={composing} name={s.display_name} userId={s.user_id} onClose={() => setComposing(false)}
        onSend={(note, when) => { setComposing(false); if (when) onConnect(s, note, when); else onConnect(s, note); }} />
    </article>
  );
}
