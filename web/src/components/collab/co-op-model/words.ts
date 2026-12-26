// Plain words for what the API sends, and exact number handling (whole cents and hundredths of a percent, no floats).
import { formatNumber } from "@/lib/format";
import type { Coop, DataEntry, Decision, Licence, PlaceKind, Round, RoundChange, Rulebook, TodoKind, Version } from "./client";

export const DECISION_WORD: Record<Decision["status"], string> = {
  open: "Open", applied: "Passed", not_applied: "Passed, but could not be carried out", rejected: "Did not pass", withdrawn: "Taken back",
};
export const DATA_WORD: Record<DataEntry["status"], string> = {
  pending: "Waiting for a check", active: "Checked", rejected: "Refused", withdrawn: "Withdrawn",
};
export const ROUND_WORD: Record<Round["status"], string> = {
  planned: "Waiting for its result", reported: "Result waits for a second group", done: "Finished", cancelled: "Cancelled",
};
export const VERSION_WORD: Record<Version["status"], string> = { trained: "Trained, not released", released: "Released", withdrawn: "Withdrawn" };
export const PLACES: Record<PlaceKind, { label: string; help: string }> = {
  workspace: { label: "Our group’s private server", help: "Your group trains on its own server. Agora cannot see or start the job; another group checks the result." },
  neutral_ground: { label: "A Neutral Ground room", help: "For exactly two groups. The training runs in a room that neither group controls." },
  ftlab: { label: "A fine-tuning lab", help: "A lab your group already has an agreement with does the training." },
};
export const TODO: Record<TodoKind, { text: string; button: string; tab: Tab }> = {
  representative: { text: "Your group has no representative here, so it cannot vote. Choose one.", button: "Choose a representative", tab: "members" },
  vote: { text: "A vote waits for your group’s answer.", button: "Go to the vote", tab: "votes" },
  check_data: { text: "Another group added data. Check that it looks right before it is used.", button: "Check the data", tab: "data" },
  check_model: { text: "A trained model waits for your check.", button: "Check the result", tab: "rounds" },
  record_result: { text: "A training round is open. When the training is finished, record its result.", button: "Go to the round", tab: "rounds" },
  decide_application: { text: "A group wants to join. Open a vote on it.", button: "See who applied", tab: "members" },
  delete_copies: { text: "A group that left asks you to delete your copies of its data.", button: "See the request", tab: "data" },
};
export type Tab = "overview" | "votes" | "data" | "rounds" | "models" | "members";
export const PROOF: Record<string, string> = {
  second_group: "A second group checked the same file.",
  single_group: "Only one group is in this co-op, so nobody else checked the file.",
  neutral_ground: "The file came out of the Neutral Ground room that both groups approved.",
  ftlab: "The lab delivered this file under its agreement.",
};
export const LICENCES: { value: Licence; label: string }[] = [
  { value: "custom", label: "Our own terms" }, { value: "CC-BY-4.0", label: "Creative Commons Attribution 4.0" },
  { value: "CC0-1.0", label: "Creative Commons Zero (no conditions)" }, { value: "MIT", label: "MIT licence" },
  { value: "Apache-2.0", label: "Apache licence 2.0" },
];
export const licenceName = (l: string) => LICENCES.find((x) => x.value === l)?.label ?? l;
export const DEFAULT_RULES: Rulebook = {
  voting_weights: "equal", ownership_basis: "contribution",
  exit: { notice_days: 30, data_policy: "exclude_from_future", retain_released_shares: true },
  licence: "custom", licence_text: "Members may use the model for research; outside use needs a council vote.",
  revenue_split_bps: { reserve: 1000 },
};

/** The rules as sentences, in the order the form asks for them. */
export function ruleLines(r: Rulebook): { q: string; a: string }[] {
  const days = r.exit.notice_days;
  return [
    { q: "Votes", a: r.voting_weights === "equal" ? "Every group has one vote." : "A group’s vote counts by the number of checked records it brought." },
    { q: "Ownership of a model", a: r.ownership_basis === "equal" ? "Groups with data in the round own equal shares." : "Shares follow the number of records each group had in the round." },
    { q: "Leaving", a: `${days === 0 ? "A group can leave at once." : `A group gives ${days} ${days === 1 ? "day" : "days"} of notice.`} Its data is out of new rounds at once.${r.exit.data_policy === "purge_request" ? " The others are asked to delete their copies." : ""}` },
    { q: "Shares after leaving", a: r.exit.retain_released_shares ? "A group that left keeps its share of released models." : "The share of a group that left goes to the others." },
    { q: "Licence of released models", a: licenceName(r.licence) },
    ...(r.licence_text ? [{ q: "Terms in words", a: r.licence_text }] : []),
    { q: "Kept back from income", a: `${percent(r.revenue_split_bps.reserve)} stays with the co-op; the rest follows the shares.` },
  ];
}
/** 3333 (hundredths of a percent) as "33.33%", exact. */
export function percent(bps: number): string {
  const rest = bps % 100;
  return `${Math.floor(bps / 100)}${rest ? `.${String(rest).padStart(2, "0").replace(/0$/, "")}` : ""}%`;
}
/** "12.5" as 1250; null when it is not a percentage from 0 to 100 with at most two decimals. */
export function parsePercent(s: string): number | null {
  const v = hundredths(s);
  return v !== null && v <= 10_000 ? v : null;
}
/** "1200.50" as 120050 without floating point; null when it is not such a number. */
export function hundredths(s: string): number | null {
  const m = /^(\d{1,12})(?:[.,](\d{1,2}))?$/.exec(s.trim());
  return m ? Number(m[1]) * 100 + Number((m[2] ?? "").padEnd(2, "0")) : null;
}
export function money(minor: number, currency: string): string {
  return `${formatNumber(Math.floor(minor / 100))}.${String(minor % 100).padStart(2, "0")} ${currency}`;
}
export const records = (n: number) => `${formatNumber(n)} ${n === 1 ? "record" : "records"}`;
export const sentence = (s: string) => (s ? `${s[0]!.toUpperCase()}${s.slice(1)}${/[.!?]$/.test(s) ? "" : "."}` : s);
export const groupName = (coop: Coop, id: string | null | undefined) =>
  coop.members.find((m) => m.group_id === id)?.group_name ?? "A former group";
export const mySeat = (coop: Coop) => coop.my_groups.find((g) => g.is_representative);
export function changeText(coop: Coop, x: RoundChange): string {
  const who = groupName(coop, x.group_id);
  if (x.event === "sent_back") return `${who} sent the result back: ${x.reason ?? ""}`;
  if (x.event === "data_withdrawn") return `${who} withdrew “${x.name ?? "a dataset"}”${x.after_training ? " after a result was recorded" : ""}.`;
  if (x.event === "cancelled") return `Cancelled: ${x.reason ?? ""}`;
  return x.reason ?? "";
}
