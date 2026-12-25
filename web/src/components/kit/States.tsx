"use client";
import Link from "next/link";
import { useState, type ReactNode } from "react";
import { Glyph } from "../Glyph";
import type { GlyphName } from "@/lib/glyphs";

export interface StateAction { label: string; href?: string; onClick?: () => void }

function ActionButton({ a, primary }: { a: StateAction; primary: boolean }) {
  const cls = `btn${primary ? " btn-primary" : ""}`;
  return a.href ? <Link href={a.href} className={cls}>{a.label}</Link>
    : <button type="button" className={cls} onClick={a.onClick}>{a.label}</button>;
}

/** Designed empty state (redesign 5.1): a faint icon, a short title, one or two lines of guidance and up to two
 * actions (the first is primary). `compact` for inside cards and lists: a left-aligned line with outlined buttons, so a
 * screen shows one centred empty state at most. `headingLevel` when the title names the section it stands in for. */
export function EmptyState({ glyph = "empty", title, text, actions = [], compact = false, headingLevel, children }: {
  glyph?: GlyphName; title?: ReactNode; text?: ReactNode; actions?: StateAction[]; compact?: boolean; headingLevel?: 2 | 3; children?: ReactNode;
}) {
  const Title = headingLevel === 2 ? "h2" : headingLevel === 3 ? "h3" : "p";
  return (
    <div className={`kit-empty${compact ? " kit-empty-compact" : ""}`}>
      <Glyph k={glyph} size={compact ? "lg" : "xl"} className="kit-empty-glyph empty-glyph" />
      {title && <Title className="kit-empty-title">{title}</Title>}
      {text && <p className="kit-empty-text">{text}</p>}
      {actions.length > 0 && (
        <div className="kit-empty-acts">
          {actions.slice(0, 2).map((a, i) => <ActionButton key={a.label} a={a} primary={i === 0 && !compact} />)}
        </div>
      )}
      {children}
    </div>
  );
}

/** Error with a retry (redesign 5.3). After three failed retries it also points to support. */
export function ErrorState({ message, onRetry, retryLabel = "Try again", supportHref = "/help",
  supportText = "Still having trouble? Contact support", compact = false }: {
  message: ReactNode; onRetry?: () => void; retryLabel?: string; supportHref?: string; supportText?: string; compact?: boolean;
}) {
  const [tries, setTries] = useState(0);
  return (
    <div role="alert" className={`kit-error${compact ? " kit-error-compact" : ""}`}>
      <Glyph k="mistake" size="md" className="kit-error-glyph" />
      <div className="kit-error-body">
        <p className="kit-error-msg">{message}</p>
        {tries >= 3 && <p className="kit-error-more"><Link href={supportHref}>{supportText}</Link></p>}
      </div>
      {onRetry && (
        <button type="button" className="btn btn-sm" onClick={() => { setTries((n) => n + 1); onRetry(); }}>{retryLabel}</button>
      )}
    </div>
  );
}
