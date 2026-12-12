/**
 * Cosmic ladder rank badges (the founder picked "direction 1" on 2026-12-10).
 *
 * Tiers, low to high, are bigger things in space: Scholar = moon, Encyclopedist = planet, Psychohistorian = star,
 * First Speaker = nebula, Bombadil = galaxy. Levels add orbit rings: Rama 0, Delta-V 1, Baxter 2, Axiom 3, Parallax 4.
 * Clean flat line art, one stroke weight, Agora Dusk colours from the theme variables (so light, dark and high
 * contrast themes all work). Under 32px use `tiny`: the object alone, drawn bolder; the level lives in the text.
 * Finn (the mascot) is deliberately not part of rank art.
 */
import type { ReactElement } from "react";

export const TIERS = ["Scholar", "Encyclopedist", "Psychohistorian", "First Speaker", "Bombadil"] as const;
export const LEVELS = ["Rama", "Delta-V", "Baxter", "Axiom", "Parallax"] as const;
export const TIER_OBJECT = ["moon", "planet", "star", "nebula", "galaxy"] as const;

/** Step 1..25 to [tier index 0..4, level index 0..4]. Out-of-range steps are clamped. */
export function stepParts(step: number): [number, number] {
  const s = Math.min(25, Math.max(1, Math.round(step || 1))) - 1;
  return [Math.floor(s / 5), s % 5];
}

export function rankName(step: number): string {
  const [t, l] = stepParts(step);
  return `${TIERS[t]} · ${LEVELS[l]}`;
}

const PRIMARY = "var(--primary)";
const INK = "var(--text)";
const PINK = "var(--pink)";
const ORANGE = "var(--orange)";

/** The tier object, drawn in a 24x24 box centred on (12, 12). `w` is the stroke width. */
export function TierObject({ tier, w }: { tier: number; w: number }): ReactElement {
  const k = tier >= 3 ? 1.15 : 1; // nebula and galaxy are drawn larger: keep one stroke weight on screen
  const line = { fill: "none", strokeWidth: w / k, strokeLinecap: "round" as const, strokeLinejoin: "round" as const };
  switch (tier) {
    case 0: // moon: a crescent opening to the upper right, with a small pink star beside it
      return (
        <g>
          <path d="M14.6 4.4 A8 8 0 1 0 19.7 14.2 A6.4 6.4 0 0 1 14.6 4.4 Z" stroke={PRIMARY} {...line} />
          <circle cx="18.6" cy="5.6" r={w * 0.62} fill={PINK} />
        </g>
      );
    case 1: // planet: a globe with two bands, and a pink moonlet
      return (
        <g>
          <circle cx="12" cy="12.4" r="7.4" stroke={PRIMARY} {...line} />
          <path d="M5.4 14.6 C9.5 13.6 14 10.6 17.6 7.4" stroke={INK} {...line} />
          <path d="M7.2 17.8 C11.2 16.9 15.6 14.4 19.1 11.4" stroke={INK} {...line} />
          <circle cx="19.6" cy="4.6" r={w * 0.62} fill={PINK} />
        </g>
      );
    case 2: // star: a four-point sparkle with concave sides
      return (
        <g>
          <path d="M12 3.2 Q13 11 20.8 12 Q13 13 12 20.8 Q11 13 3.2 12 Q11 11 12 3.2 Z" stroke={INK} {...line} />
          <circle cx="18.8" cy="5" r={w * 0.62} fill={PINK} />
        </g>
      );
    case 3: // nebula: a soft cloud with a curl inside and a glowing core (drawn 15% larger, same stroke weight)
      return (
        <g transform="translate(12 12) scale(1.15) translate(-12 -12)">
          <path
            d="M7.3 6.6 C9.2 5 11.4 6.4 13.2 5.5 C15.6 4.3 18.8 5 18.9 8.1 C19 10 20.6 10.9 20.2 13.1 C19.7 15.8 16.6 15.4 15 17 C13 19 9.6 18.6 7.7 17 C5.8 15.4 3.9 14.7 4.2 12 C4.4 9.9 5.4 8.2 7.3 6.6 Z"
            stroke={PRIMARY} {...line} />
          <path d="M10 13.4 C9.2 11.2 11 9.6 12.6 10.2 C14 10.8 13.8 12.8 12.4 13" stroke={INK} {...line} />
          <circle cx="15.2" cy="12.9" r={(w * 0.62) / k} fill={ORANGE} />
          <circle cx="11.9" cy="11.6" r={(w * 0.45) / k} fill={PINK} />
        </g>
      );
    default: // galaxy: a spiral with a bright core and two stray stars (drawn 15% larger, same stroke weight)
      return (
        <g transform="translate(12 12) scale(1.15) translate(-12 -12)">
          <path d="M12 12 C12 10.6 13.8 10.4 14.4 11.6 C15.4 13.6 13.2 15.8 10.8 15.2 C7.6 14.4 7 10 9.4 7.8 C12.4 5 17.6 6.4 18.6 10.6 C19.4 14.2 17.4 17.6 14.6 19.2"
            stroke={INK} {...line} />
          <path d="M9.4 7.8 C8.6 6.2 7.6 5.4 6.6 5" stroke={PRIMARY} {...line} />
          <path d="M14.6 19.2 C13.6 19.8 12.6 20 11.6 20" stroke={PRIMARY} {...line} />
          <circle cx="12.4" cy="12.4" r={(w * 0.9) / k} fill={ORANGE} />
          <circle cx="5.4" cy="6.4" r={(w * 0.45) / k} fill={PINK} />
          <circle cx="19.4" cy="17.8" r={(w * 0.45) / k} fill={PINK} />
        </g>
      );
  }
}

export interface CosmicBadgeProps {
  /** 1 (Scholar · Rama) to 25 (Bombadil · Parallax). */
  step: number;
  /** Rendered size in px (default 48). */
  size?: number;
  /** Object only, bolder, for 16-31px (next to names). Defaults to true below 32px. */
  tiny?: boolean;
  /** Accessible name; defaults to the rank name. Pass "" when the name is already written next to the badge. */
  label?: string;
  className?: string;
}

/** One cosmic ladder badge. Pure SVG, no network, safe to render in long lists. */
export function CosmicBadge({ step, size = 48, tiny, label, className }: CosmicBadgeProps): ReactElement {
  const [tier, level] = stepParts(step);
  const small = tiny ?? size < 32;
  const name = label ?? rankName(step);
  const a11y = name ? { role: "img", "aria-label": name } : { "aria-hidden": true };
  if (small) {
    return (
      <svg viewBox="2 2 20 20" width={size} height={size} className={className} {...a11y} focusable="false"
        style={{ flex: "none", verticalAlign: "middle", overflow: "visible" }}>
        <TierObject tier={tier} w={2.1} />
      </svg>
    );
  }
  // Full badge: the object in the middle and `level` orbit rings around it (Rama has none).
  const rings = Array.from({ length: level }, (_, i) => 15 + i * 2.6);
  return (
    <svg viewBox="0 0 48 48" width={size} height={size} className={className} {...a11y} focusable="false"
      style={{ flex: "none", verticalAlign: "middle" }}>
      <g transform="translate(24 24) scale(1.12) translate(-12 -12)">
        <TierObject tier={tier} w={1.7} />
      </g>
      {rings.map((r) => (
        <circle key={r} cx="24" cy="24" r={r} fill="none" stroke={PRIMARY} strokeWidth={1.1} opacity={0.75} />
      ))}
    </svg>
  );
}
