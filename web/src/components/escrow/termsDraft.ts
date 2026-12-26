// The terms form's state: from a deal, to the API, and what is still wrong with it (one sentence per field).
import type { Deal, DealOptions, MilestoneIn, TermsIn } from "@/lib/api/escrow";
import { bpsOf, minorText, money, toMinor } from "./words";

export interface StepDraft { key: number; description: string; amount: string; condition: string; hash: string; fileName: string; param: string; date: string; keep?: Record<string, unknown> }
export interface TermsDraft {
  title: string; deliverable: string; purpose: string; currency: string; total: string; steps: StepDraft[];
  date: string; review: string; grace: string; licence: string; expertise: string;
  /** Ownership of registered work passes to the buyer: which titles, and how much of each (percent as typed). */
  transfer: boolean; titles: string[]; share: string;
}

let keys = 0;
export const blankStep = (): StepDraft => ({ key: ++keys, description: "", amount: "", condition: "both_sign_off", hash: "", fileName: "", param: "", date: "" });
export const blankTerms = (o?: Partial<DealOptions>): TermsDraft => ({
  title: "", deliverable: "", purpose: "other", currency: "USD", total: "", steps: [blankStep()], date: "",
  review: String(o?.review_window_hours ?? 72), grace: String(o?.grace_hours ?? 48), licence: "", expertise: "", transfer: false, titles: [], share: "",
});

/** A date input means "until the end of that day", where the person is. */
const dayEnd = (d: string) => (d ? new Date(`${d}T23:59:00`).toISOString() : null);
const toDay = (iso: string | null | undefined) => {
  if (!iso) return "";
  const d = new Date(iso);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};
export const today = () => toDay(new Date().toISOString());
/** An unchanged date is sent back exactly as it was: a form that only shows days must not move the hour. */
const sameDay = (day: string, old: string | null | undefined) => (old && toDay(old) === day ? old : dayEnd(day));

export function fromDeal(deal: Deal): TermsDraft {
  const c = deal.card ?? {};
  return {
    title: deal.title, deliverable: c.deliverable || deal.description || "", purpose: deal.purpose ?? "other", currency: deal.currency,
    total: minorText(deal.total_minor, deal.currency), date: toDay(c.delivery_deadline), review: String(c.review_window_hours ?? 72),
    grace: String(c.grace_hours ?? 48), licence: c.licence?.terms ?? "", expertise: (c.expertise ?? []).join(", "),
    transfer: !!c.licence?.transfer_share_bps, titles: c.licence?.ipregistry_record_ids ?? [], share: c.licence?.transfer_share_bps ? String(c.licence.transfer_share_bps / 100) : "",
    steps: (deal.milestones ?? []).map((m) => ({
      ...blankStep(), description: m.description, amount: minorText(m.amount_minor, deal.currency), condition: m.condition, date: toDay(m.deadline),
      hash: String(m.params?.sha256 ?? ""), param: String(m.params?.seal_id ?? m.params?.threshold ?? ""), keep: m.params,
    })),
  };
}

export const sumOf = (t: TermsDraft) => t.steps.reduce((s, x) => s + (toMinor(x.amount, t.currency) ?? 0), 0);

export function problemsOf(t: TermsDraft, max?: number): string[] {
  const out: string[] = [];
  if (!t.title.trim()) out.push("Give the deal a title.");
  if (!t.deliverable.trim()) out.push("Say what is delivered.");
  t.steps.forEach((s, i) => {
    const at = t.steps.length > 1 ? `Step ${i + 1}: ` : "";
    if (toMinor(s.amount, t.currency) === null) out.push(`${at}enter a price above zero${t.currency === "BTC" ? " with up to 8 decimals" : " with up to 2 decimals"}.`);
    if (s.condition === "hash_match" && !/^[0-9a-f]{64}$/.test(s.hash)) out.push(`${at}choose the agreed file.`);
    if (s.condition === "deadline" && !s.date) out.push(`${at}choose the date.`);
    if (s.condition === "seal_unsealed" && !s.param.trim()) out.push(`${at}enter the id of the sealed result.`);
    if (s.condition === "score_threshold" && !Number.isFinite(Number(s.param || NaN))) out.push(`${at}enter the score to reach.`);
    if (s.date && s.date < today()) out.push(`${at}the date is in the past.`);
  });
  const total = toMinor(t.total, t.currency), sum = sumOf(t);
  if (t.steps.length > 1 && total !== null && total !== sum) out.push(`The steps add up to ${money(sum, t.currency)}, not to the total of ${money(total, t.currency)}.`);
  if (max && sum > max) out.push(`A deal can be at most ${money(max, t.currency)}.`);
  if (t.date && t.date < today()) out.push("The delivery date is in the past.");
  if (t.transfer) {
    if (!t.titles.length) out.push("Ownership: choose the work that changes hands.");
    if (!bpsOf(t.share)) out.push("Ownership: enter the share that passes to the buyer, from 0.01 to 100%.");
  }
  const hours = (v: string, low: number) => /^\d{1,4}$/.test(v.trim()) && Number(v) >= low;
  if (!hours(t.review, 1) || Number(t.review) > 2160) out.push("Time to review: enter whole hours, from 1 to 2160.");
  if (!hours(t.grace, 0) || Number(t.grace) > 2160) out.push("Extra time: enter whole hours, from 0 to 2160.");
  return out;
}

function params(s: StepDraft): Record<string, unknown> {
  if (s.condition === "hash_match") return { sha256: s.hash };
  if (s.condition === "seal_unsealed") return { seal_id: s.param.trim() };
  if (s.condition === "score_threshold") return { ...s.keep, threshold: Number(s.param) };
  return s.condition === "referee_check" ? (s.keep ?? {}) : {};
}

export function toApi(t: TermsDraft, was?: Deal): Required<Pick<TermsIn, "title" | "purpose" | "card" | "milestones" | "currency">> {
  const milestones: MilestoneIn[] = t.steps.map((s, i) => ({
    description: s.description.trim() || (t.steps.length === 1 ? t.title.trim() : `Step ${i + 1}`), amount_minor: toMinor(s.amount, t.currency)!,
    condition: s.condition, params: params(s), deadline: s.date ? sameDay(s.date, was?.milestones?.[i]?.deadline) : null,
  }));
  return {
    title: t.title.trim(), purpose: t.purpose, currency: t.currency, milestones,
    card: {
      ...(was?.card ?? {}), deliverable: t.deliverable.trim(), licence: { ...(was?.card?.licence ?? {}), terms: t.licence.trim(), ...(t.titles.length || was ? { ipregistry_record_ids: t.titles } : {}),
        transfer_share_bps: t.transfer ? bpsOf(t.share) ?? undefined : undefined },
      review_window_hours: Number(t.review), grace_hours: Number(t.grace), delivery_deadline: t.date ? sameDay(t.date, was?.card?.delivery_deadline) : null,
      expertise: t.expertise.split(",").map((x) => x.trim()).filter(Boolean),
    },
  };
}
