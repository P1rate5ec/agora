"use client";
import Link from "next/link";
import { forwardRef, useId, type ButtonHTMLAttributes, type ReactNode } from "react";
import { Glyph } from "../Glyph";
import { GLYPHS, type GlyphName } from "@/lib/glyphs";

type IconSpec = GlyphName | ReactNode;
/** The one "More" (overflow) icon: three dots, used by every overflow button that opens a sheet of actions. */
export const MoreIcon = <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true" fill="currentColor"><circle cx="4" cy="10" r="1.7" /><circle cx="10" cy="10" r="1.7" /><circle cx="16" cy="10" r="1.7" /></svg>;
const isGlyphName = (s: string): s is GlyphName => Object.prototype.hasOwnProperty.call(GLYPHS, s);
/** A glyph name renders as its kanji; any other string ("×", "⋯") or node renders as decorative text. */
const renderIcon = (icon: IconSpec, size: "sm" | "md" | "lg" = "md") =>
  typeof icon === "string" && isGlyphName(icon) ? <Glyph k={icon} size={size} />
    : <span aria-hidden="true" className={`kit-icon${typeof icon === "string" ? " kit-icon-text" : ""}`}>{icon}</span>;

export interface IconButtonProps extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, "children"> {
  /** Accessible name (required: the button shows only an icon). Also the hover tooltip. */
  label: string;
  /** A glyph name from lib/glyphs (rendered as the kanji) or any decorative node (an inline SVG, "×"). */
  icon: IconSpec;
  variant?: "ghost" | "outline" | "filled";
  /** Toggle buttons: sets aria-pressed. */
  pressed?: boolean;
  /** Optional count shown beside the icon (likes, replies). Keep it out of `label`: the button's name is the label
   * ("Like"), the count is its description ("37"), so it is announced once; state goes in `pressed`, not the label. */
  count?: number;
}

/** Icon-only button with a 44x44 minimum target, an accessible name and press feedback. */
export const IconButton = forwardRef<HTMLButtonElement, IconButtonProps>(function IconButton(
  { label, icon, variant = "ghost", pressed, count, className, type = "button", "aria-describedby": describedBy, ...rest }, ref,
) {
  const countId = useId();
  const described = [count !== undefined ? countId : null, describedBy].filter(Boolean).join(" ") || undefined;
  return (
    // The name is visually hidden text, not aria-label: an aria-label that differs from the visible count or glyph
    // trips WCAG 2.5.3 (label in name) for speech users. Callers may still pass aria-label to override.
    // The count is hidden from the name and read once as the description ("Like, toggle button, 37").
    <button ref={ref} type={type} title={label} aria-pressed={pressed} aria-describedby={described}
      className={`kit-icon-btn kit-icon-btn-${variant}${count !== undefined ? " has-count" : ""}${className ? ` ${className}` : ""}`} {...rest}>
      {renderIcon(icon)}
      <span className="sr-only">{label}</span>
      {count !== undefined && <span id={countId} className="kit-count" aria-hidden="true">{count}</span>}
    </button>
  );
});

/** Link styled as an icon button (same 44x44 target and accessible name). */
export function IconLink({ href, label, icon, className }: { href: string; label: string; icon: IconSpec; className?: string }) {
  return (
    <Link href={href} title={label} className={`kit-icon-btn kit-icon-btn-ghost${className ? ` ${className}` : ""}`}>
      {renderIcon(icon)}<span className="sr-only">{label}</span>
    </Link>
  );
}

/** Floating action button (redesign 3.1): a 56px circle bottom-right, above the phone bottom nav and the safe area.
 * `extended` also shows the label as text. Pass `href` for a link, else `onClick`. One per screen. */
export function Fab({ label, icon = "voice", onClick, href, extended = false, className }: {
  label: string; icon?: IconSpec; onClick?: () => void; href?: string; extended?: boolean; className?: string;
}) {
  const cls = `kit-fab${extended ? " kit-fab-extended" : ""}${className ? ` ${className}` : ""}`;
  const inner = <>{renderIcon(icon, "lg")}{extended ? <span className="kit-fab-label">{label}</span> : <span className="sr-only">{label}</span>}</>;
  if (href) return <Link href={href} className={cls} title={label}>{inner}</Link>;
  return <button type="button" className={cls} onClick={onClick} title={label}>{inner}</button>;
}
