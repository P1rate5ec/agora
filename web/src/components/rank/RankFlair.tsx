"use client";
import type { Flair } from "@/lib/api/reputation";
import { useFlair } from "@/lib/members";
import { CosmicBadge } from "./CosmicBadge";

/** Reddit-flair-style rank next to a name: tiny cosmic badge + "Scholar · Axiom". Renders nothing when the member
 * hides their rank. Pass `flair` when the list already has it (e.g. forum author cards), else `userId`. */
export function RankFlair({ userId, flair }: { userId?: string | null; flair?: Flair | null }) {
  const fetched = useFlair(flair === undefined ? userId : null);
  const f = flair === undefined ? fetched : flair;
  if (!f) return null;
  return (
    <span className="flair" title={`Rank: ${f.name}`}>
      <CosmicBadge step={f.step} size={18} label="" />
      <span className="flair-text"><span className="sr-only">Rank: </span>{f.tier} · {f.level}</span>
    </span>
  );
}
