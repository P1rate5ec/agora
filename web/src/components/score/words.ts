import type { ScoreProposal, ScoreSide, ScoreStatus, SheetField } from "@/lib/api/score";

export const nameOf = (p: ScoreProposal, side: ScoreSide) =>
  (side === "model" ? p.model_group_name : p.data_group_name) ?? (side === "model" ? "The model's group" : "The data's group");
export const otherSide = (s: ScoreSide): ScoreSide => (s === "model" ? "data" : "model");
export const groupId = (p: ScoreProposal, side: ScoreSide) => (side === "model" ? p.model_group_id : p.data_group_id);

export const STATUS: Record<ScoreStatus, string> = {
  proposed: "Waiting for approval", open: "Adding files", scored: "Waiting for signatures", released: "Signed", wiped: "Signed, files erased",
  rejected: "Declined", cancelled: "Cancelled", expired: "Ran out of time", failed: "Stopped",
};
export const OVER: Partial<Record<ScoreStatus, string>> = {
  rejected: "One side said no. Nothing was run.", cancelled: "One side stopped it. No numbers were released and the files were erased.",
  expired: "It took too long. No numbers were released and the files were erased.",
  failed: "It could not go on. No numbers were released and the files were erased.",
};

/** A score that was stopped after the files came in is `wiped` like a signed one, but nothing was released. */
export const overText = (p: ScoreProposal) => (p.status === "wiped" && !p.released ? OVER.cancelled : OVER[p.status]);
export const statusText = (p: ScoreProposal) => (p.status === "wiped" && !p.released ? "Stopped, files erased" : STATUS[p.status]);

/** "false_alarms" reads as "False alarms". */
export const label = (name: string) => { const s = name.replaceAll("_", " "); return s.charAt(0).toUpperCase() + s.slice(1); };
/** What somebody typed as a number's name, as the name the program has to print. */
export const machineName = (text: string) =>
  text.normalize("NFKD").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^[^a-z]+/, "").slice(0, 40).replace(/_+$/, "");
export const rangeText = (f: SheetField) => `${f.min.toLocaleString("en")} to ${f.max.toLocaleString("en")}, ${f.decimals ? `${f.decimals} decimal${f.decimals === 1 ? "" : "s"}` : "whole numbers"}`;
