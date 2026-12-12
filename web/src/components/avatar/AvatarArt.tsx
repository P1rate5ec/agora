/**
 * Builder avatars: flat art in the Agora Dusk palette, drawn from a spec of part ids (services avatars catalogue).
 * Original artwork; one outline weight, like the cosmic ladder badges. The sky object behind the head is the tier
 * object from the rank badges (unlocked by rank on the server).
 */
import type { ReactElement } from "react";
import type { AvatarSpec } from "@/lib/api/avatars";
import { TierObject } from "../rank/CosmicBadge";

/** Mirrors services/agora/modules/avatars/data/catalogue.json (a test keeps the two in step). */
export const AVATAR_COLORS: Record<string, Record<string, string>> = {
  bg: { dusk: "#2a2140", night: "#16121f", violet: "#5b3f8f", sunset: "#c2507a", ember: "#d9783f", moss: "#3f7a52", sky: "#3d5f8f" },
  skin: { s1: "#f6dcc8", s2: "#e9bf9a", s3: "#c98f63", s4: "#a4693f", s5: "#7a4a2b", s6: "#4f2f1c", lilac: "#c9b3f2", mint: "#a7e3bd" },
  hair_color: { black: "#1c1726", brown: "#5a3a24", auburn: "#8f3f24", blond: "#d8b25a", grey: "#a9a3b5", violet: "#9b7bd8", pink: "#f08bb8", green: "#6fcf8f" },
  top_color: { violet: "#9b7bd8", pink: "#f08bb8", orange: "#f2a65a", green: "#6fcf8f", night: "#2a2140", white: "#efe9f7" },
};
export const AVATAR_DEFAULT: AvatarSpec = {
  bg: "dusk", cosmos: "moon", skin: "s2", hair: "short", hair_color: "black", eyes: "dots", mouth: "smile", top: "tee",
  top_color: "violet", extra: "none",
};
const COSMOS_TIER: Record<string, number> = { moon: 0, planet: 1, star: 2, nebula: 3, galaxy: 4 };

const INK = "#140f1c";
const LIGHT = "#efe9f7";
const PINK = "#f08bb8";
const ORANGE = "#f2a65a";
const PURPLE = "#bb9af7";
const W = 1.6;

const col = (slot: string, id: string | undefined): string =>
  AVATAR_COLORS[slot]?.[id ?? ""] ?? AVATAR_COLORS[slot]?.[AVATAR_DEFAULT[slot] ?? ""] ?? "#888";

function HairBack({ kind, c }: { kind: string; c: string }) {
  if (kind === "long") return <path d="M18.5 27 C17 12 47 12 45.5 27 L47 47 L39 47 L39 33 L25 33 L25 47 L17 47 Z" fill={c} stroke={INK} strokeWidth={W} strokeLinejoin="round" />;
  if (kind === "bun") return <circle cx="32" cy="12.5" r="5.2" fill={c} stroke={INK} strokeWidth={W} />;
  return null;
}

function HairFront({ kind, c }: { kind: string; c: string }) {
  const s = { fill: c, stroke: INK, strokeWidth: W, strokeLinejoin: "round" as const };
  switch (kind) {
    case "short":
    case "long":
    case "bun":
      return <path d="M19 28 C18 14 46 14 45 28 C42.5 23 38 20.5 33 21.5 C29 22.3 23 23 19 28 Z" {...s} />;
    case "buzz":
      return <path d="M19.6 25.5 C21 15.5 43 15.5 44.4 25.5 C38 21.6 26 21.6 19.6 25.5 Z" {...s} />;
    case "curly":
      return (
        <g {...s}>
          {[[20.5, 24, 4], [24.5, 18.5, 4.4], [31, 16, 4.8], [37.6, 18.4, 4.4], [43, 23.6, 4], [27.5, 21.5, 3.6], [35.5, 21.5, 3.6]].map(([x, y, r]) => (
            <circle key={`${x}-${y}`} cx={x} cy={y} r={r} />
          ))}
        </g>
      );
    case "wrap":
      return (
        <g>
          <path d="M18.4 30 C16.5 12 47.5 12 45.6 30 C44 25 40 22.5 32 22.5 C24 22.5 20 25 18.4 30 Z" {...s} />
          <path d="M24 16.5 C28 19.5 36 19.5 40 16.5" fill="none" stroke={INK} strokeWidth={W} strokeLinecap="round" />
        </g>
      );
    default:
      return null;
  }
}

function Eyes({ kind }: { kind: string }) {
  const line = { fill: "none", stroke: INK, strokeWidth: W, strokeLinecap: "round" as const };
  const dots = <><circle cx="27" cy="29.5" r="1.7" fill={INK} /><circle cx="37" cy="29.5" r="1.7" fill={INK} /></>;
  switch (kind) {
    case "happy":
      return <><path d="M24.8 30.4 Q27 27.6 29.2 30.4" {...line} /><path d="M34.8 30.4 Q37 27.6 39.2 30.4" {...line} /></>;
    case "wink":
      return <><circle cx="27" cy="29.5" r="1.7" fill={INK} /><path d="M34.8 29.8 L39.2 29.8" {...line} /></>;
    case "sleepy":
      return <><path d="M24.8 29.4 Q27 31.4 29.2 29.4" {...line} /><path d="M34.8 29.4 Q37 31.4 39.2 29.4" {...line} /></>;
    case "round_glasses":
      return <>{dots}<circle cx="27" cy="29.5" r="4.3" {...line} /><circle cx="37" cy="29.5" r="4.3" {...line} /><path d="M31.3 29.5 L32.7 29.5" {...line} /></>;
    case "square_glasses":
      return <>{dots}<rect x="22.6" y="25.8" width="8.6" height="7.4" rx="1.2" {...line} /><rect x="32.8" y="25.8" width="8.6" height="7.4" rx="1.2" {...line} /><path d="M31.2 29 L32.8 29" {...line} /></>;
    default:
      return dots;
  }
}

function Mouth({ kind }: { kind: string }) {
  const line = { fill: "none", stroke: INK, strokeWidth: W, strokeLinecap: "round" as const };
  switch (kind) {
    case "grin":
      return <path d="M27.4 35 L36.6 35 Q36 40 32 40 Q28 40 27.4 35 Z" fill={LIGHT} stroke={INK} strokeWidth={W} strokeLinejoin="round" />;
    case "flat":
      return <path d="M28.8 36 L35.2 36" {...line} />;
    case "open":
      return <ellipse cx="32" cy="36.4" rx="2.2" ry="2.6" fill={INK} />;
    case "smirk":
      return <path d="M28.6 36.2 Q33 37.6 35.8 34.4" {...line} />;
    default:
      return <path d="M28.2 35.2 Q32 38.8 35.8 35.2" {...line} />;
  }
}

function Top({ kind, c }: { kind: string; c: string }) {
  const s = { stroke: INK, strokeWidth: W, strokeLinejoin: "round" as const };
  const body = "M9 65 C9 51 19 45.5 32 45.5 C45 45.5 55 51 55 65 Z";
  switch (kind) {
    case "hoodie":
      return (
        <g>
          <path d="M19 49 C19 41 45 41 45 49 L45 55 L19 55 Z" fill={c} {...s} />
          <path d={body} fill={c} {...s} />
          <path d="M24 46.5 C26 51 38 51 40 46.5" fill="none" {...s} />
          <path d="M29 50 L28.4 56 M35 50 L35.6 56" fill="none" stroke={INK} strokeWidth={W} strokeLinecap="round" />
        </g>
      );
    case "collar":
      return (
        <g>
          <path d={body} fill={c} {...s} />
          <path d="M25.5 45.8 L32 51.5 L29 54 L24 47.6 Z M38.5 45.8 L32 51.5 L35 54 L40 47.6 Z" fill={LIGHT} {...s} />
        </g>
      );
    case "labcoat":
      return (
        <g>
          <path d={body} fill={LIGHT} {...s} />
          <path d="M26 46 L32 56 L38 46 Z" fill={c} {...s} />
          <path d="M32 56 L32 65" stroke={INK} strokeWidth={W} />
          <path d="M40 55 L45 55" stroke={INK} strokeWidth={W} strokeLinecap="round" />
        </g>
      );
    case "sweater":
      return (
        <g>
          <path d={body} fill={c} {...s} />
          <path d="M25 46.4 C27 49.6 37 49.6 39 46.4" fill="none" {...s} />
          <path d="M14 58 L50 58" stroke={INK} strokeWidth={W * 0.8} strokeDasharray="1.6 2.2" />
        </g>
      );
    default:
      return (
        <g>
          <path d={body} fill={c} {...s} />
          <path d="M26 46 C27.5 49.2 36.5 49.2 38 46" fill="none" {...s} />
        </g>
      );
  }
}

function Extra({ kind }: { kind: string }) {
  const line = { fill: "none", stroke: INK, strokeWidth: W, strokeLinecap: "round" as const };
  switch (kind) {
    case "headphones":
      return (
        <g>
          <path d="M17.6 30 C16 10 48 10 46.4 30" fill="none" stroke={INK} strokeWidth={W * 2.2} strokeLinecap="round" />
          <rect x="14.6" y="26" width="5.4" height="9" rx="2.2" fill={PINK} stroke={INK} strokeWidth={W} />
          <rect x="44" y="26" width="5.4" height="9" rx="2.2" fill={PINK} stroke={INK} strokeWidth={W} />
        </g>
      );
    case "pencil":
      return (
        <g transform="rotate(-38 47 22)">
          <rect x="44.8" y="12" width="4.4" height="16" fill={ORANGE} stroke={INK} strokeWidth={W} />
          <path d="M44.8 28 L47 32 L49.2 28 Z" fill={LIGHT} stroke={INK} strokeWidth={W} strokeLinejoin="round" />
        </g>
      );
    case "scarf":
      return (
        <g>
          <path d="M22 45 C26 49.5 38 49.5 42 45 L42.6 48.6 C38 53 26 53 21.4 48.6 Z" fill={PINK} stroke={INK} strokeWidth={W} strokeLinejoin="round" />
          <path d="M37 50.5 L39 58 L43 57 L40.4 49.6" fill={PINK} stroke={INK} strokeWidth={W} strokeLinejoin="round" />
        </g>
      );
    case "star_pin":
      return <path d="M42 52 Q42.5 55.5 46 56 Q42.5 56.5 42 60 Q41.5 56.5 38 56 Q41.5 55.5 42 52 Z" fill="#ffe7a8" stroke={INK} strokeWidth={W * 0.8} strokeLinejoin="round" />;
    case "orbit_halo":
      return <ellipse cx="32" cy="10.5" rx="11" ry="3" {...line} stroke={PURPLE} strokeWidth={W * 1.2} />;
    default:
      return null;
  }
}

/** The avatar picture alone (square SVG). `label` names it for screen readers; "" hides it (name shown nearby). */
export function AvatarArt({ spec, size = 40, label = "" }: { spec: AvatarSpec; size?: number; label?: string }): ReactElement {
  const p = { ...AVATAR_DEFAULT, ...spec };
  const skin = col("skin", p.skin);
  const hair = col("hair_color", p.hair_color);
  const tier = COSMOS_TIER[p.cosmos ?? ""];
  const a11y = label ? { role: "img", "aria-label": label } : { "aria-hidden": true };
  return (
    <svg viewBox="0 0 64 64" width={size} height={size} focusable="false" {...a11y} style={{ display: "block" }}>
      <rect width="64" height="64" fill={col("bg", p.bg)} />
      {tier !== undefined && (
        <g transform="translate(43 3) scale(0.8)" style={{ ["--primary" as string]: PURPLE, ["--text" as string]: LIGHT, ["--pink" as string]: PINK, ["--orange" as string]: ORANGE }}>
          <TierObject tier={tier} w={1.8} />
        </g>
      )}
      <HairBack kind={p.hair ?? ""} c={hair} />
      <Top kind={p.top ?? ""} c={col("top_color", p.top_color)} />
      <path d="M27.5 39 L27.5 47 C29 48.6 35 48.6 36.5 47 L36.5 39 Z" fill={skin} stroke={INK} strokeWidth={W} strokeLinejoin="round" />
      <circle cx="32" cy="29" r="13" fill={skin} stroke={INK} strokeWidth={W} />
      <HairFront kind={p.hair ?? ""} c={hair} />
      <Eyes kind={p.eyes ?? ""} />
      <Mouth kind={p.mouth ?? ""} />
      <Extra kind={p.extra ?? ""} />
    </svg>
  );
}
