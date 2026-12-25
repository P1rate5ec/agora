/** The log form's content while it is being written: kept in this tab's memory only, per member, until it is saved. */
import type { AnomalyEntry } from "@/lib/api/anomaly";
import type { AnomalyFacts } from "@/lib/anomaly/signature";
import { getSessionState } from "@/lib/auth/session";

export interface Draft extends AnomalyFacts {
  label: string; free_text: string; group_id: string; seek_match: boolean; compare_meaning: boolean; scrambled: boolean;
}
export const EMPTY: Draft = {
  label: "", system: "", method: "", quantity: "", other_names: "", conditions: "", expected: "", observed: "", magnitude: "", direction: "",
  free_text: "", group_id: "", seek_match: true, compare_meaning: false, scrambled: false,
};
export const FACTS = ["system", "method", "quantity", "other_names", "conditions", "expected", "observed", "magnitude", "direction"] as const;
export const REQUIRED = ["system", "method", "quantity", "direction", "expected", "observed"] as const;

let saved: { user: string | undefined; draft: Draft } | null = null;
const user = () => getSessionState().session?.userId;
export const keepDraft = (draft: Draft) => { saved = { user: user(), draft }; };
export const keptDraft = (): Draft | null => (saved && saved.user === user() ? saved.draft : null);
export const clearDraft = () => { saved = null; };

export function draftOf(e: AnomalyEntry): Draft {
  const facts = Object.fromEntries(FACTS.map((k) => [k, e[k] ?? ""])) as unknown as AnomalyFacts;
  return { ...EMPTY, ...facts, label: e.label ?? "", free_text: e.free_text ?? "", group_id: e.group_id ?? "", seek_match: e.seek_match ?? true,
    compare_meaning: e.compare_meaning ?? false, scrambled: e.mode === "hash_only" };
}

/** Reads a copy saved by `ownCopy` back into the form; null when the file is something else. */
export function readCopy(text: string): Partial<Draft> | null {
  try {
    const { entry } = JSON.parse(text) as { entry?: Record<string, unknown> };
    if (!entry || typeof entry.system !== "string") return null;
    return Object.fromEntries([...FACTS, "label", "free_text"].map((k) => [k, typeof entry[k] === "string" ? entry[k] : ""]));
  } catch {
    return null;
  }
}

export function download(name: string, text: string): void {
  const url = URL.createObjectURL(new Blob([text], { type: "application/json" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
