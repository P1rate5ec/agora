import { formatDay } from "@/lib/format";
import type { HistoryLine, TrailLine } from "@/lib/api/ipregistry";
import { percent } from "./fields";

const LICENCE: Record<string, string> = { "CC-BY-4.0": "Creative Commons Attribution", "CC-BY-NC-4.0": "Creative Commons, not commercial", "CC0-1.0": "No conditions (CC0)", MIT: "MIT License", "Apache-2.0": "Apache License 2.0",
  "research-only": "Research only", "commercial-field": "Commercial, one field only", custom: "Own terms" };
export const licenceName = (k: string | null | undefined) => (k ? LICENCE[k] ?? k : "no licence given");

const WORK: Record<string, string> = { idea: "an idea", data: "data work", code: "code", writing: "writing", analysis: "analysis", review: "a review", funding: "funding", supervision: "supervision", other: "work" };
const SEEN: Record<string, string> = { private: "only the people on it", group: "the group", public: "every member" };

/** One event in plain words. */
export function eventText(e: Pick<HistoryLine, "kind"> & { data?: Record<string, unknown>; source?: string }, who: (id: unknown) => string, actor: string): string {
  const d = e.data ?? {};
  if (e.kind.startsWith("contribution:")) return `${actor} logged ${WORK[e.kind.slice(13)] ?? "work"}`;
  switch (e.kind) {
    case "sealed": return e.source === "vault" ? "A vault entry was sealed" : d.terms_id ? "The terms were sealed" : Number(d.version) > 1 ? `Version ${d.version} was sealed` : "The file was sealed";
    case "created": case "record_registered": return `${actor} registered it`;
    case "cosigned": case "contributor_confirmed": return `${actor} confirmed being part of it`;
    case "left_list": case "contributor_left": return `${actor} took their name off`;
    case "version_added": return `${actor} added version ${d.version}; everyone is asked to confirm again`;
    case "derived_from_added": return `${actor} added a source`;
    case "derived_from_removed": return `${actor} removed a source`;
    case "terms_attached": return `New terms: ${licenceName(d.licence_key as string)}`;
    case "licence_changed": return `${actor} changed the terms to ${licenceName(d.to as string)}`;
    case "licensed": return "Licensed to someone through a deal";
    case "owners_changed": return "The shares were changed, with everyone's yes";
    case "transfer": return d.to_owner ? `${who(d.from_owner)} gave ${percent(Number(d.share_bps ?? 0))}% to ${who(d.to_owner)}` : `A share of ${percent(Number(d.share_bps ?? 0))}% changed hands`;
    case "visibility_changed": return `${actor} changed who can see it: ${SEEN[String(d.to)] ?? "changed"}`;
    case "disputed": return actor === "Someone" ? "Someone disputed it" : `${actor} disputed it`;
    case "dispute_closed": return "The dispute was closed";
    case "dispute_unresolved": return "The dispute process ended without an agreement";
    case "objection": return `${actor} objected from outside`;
    default: return "Something was changed";
  }
}
export const trailText = (l: TrailLine, people: Record<string, string>) => eventText({ kind: l.kind, data: l.ref, source: l.source }, (id) => people[String(id)] ?? "Former member", l.actor_id ? people[l.actor_id] ?? "Former member" : "Someone");
export const dayOf = (iso: string) => formatDay(iso);
