"use client";
import { useState } from "react";
import { TERM_LIMITS, type IdeaTerms } from "@/lib/api/ideamarket";
import { isEnabled } from "@/lib/release";
import { useFeatures } from "@/lib/useFeatures";
import { amountText, money, MoneyField, parseMoney } from "@/components/deals/parts";

/** Terms as typed. `read` turns them into terms, or says what is wrong. */
export interface TermsDraft { mode: "revenue" | "credit"; pct: string; years: string; cap: string; credit: boolean; share: string; amount: string; currency: string; note: string }

export function draftOf(t?: IdeaTerms | null): TermsDraft {
  return {
    mode: t && t.revenue_share_pct === 0 ? "credit" : "revenue", pct: String(t?.revenue_share_pct || 5), years: String(t?.years ?? 5), cap: amountText(t?.cap_minor),
    credit: t?.credit !== false, share: t?.credit_share_pct ? String(t.credit_share_pct) : "", amount: amountText(t?.amount_minor), currency: t?.currency ?? "USD", note: t?.note ?? "",
  };
}

export function readTerms(d: TermsDraft): IdeaTerms | string {
  const revenue = d.mode === "revenue";
  const pct = Number(d.pct.replace(",", "."));
  const years = Number(d.years);
  const cap = d.cap.trim() ? parseMoney(d.cap) : null;
  const amount = d.amount.trim() ? parseMoney(d.amount) : null;
  const share = d.share.trim() ? Number(d.share) : null;
  if (revenue && !(pct > 0 && pct <= TERM_LIMITS.pct)) return `The share of net revenue is a number above 0 and up to ${TERM_LIMITS.pct}.`;
  if (revenue && !(Number.isInteger(years) && years >= 1 && years <= TERM_LIMITS.years)) return `The number of years is between 1 and ${TERM_LIMITS.years}.`;
  if (revenue && d.cap.trim() && !cap) return "Write the cap as an amount such as 50000 or 50000.00, or leave it empty.";
  if (d.amount.trim() && amount === null) return "Write the one-off payment as an amount such as 500 or 500.00, or leave it empty.";
  if ((amount ?? 0) > TERM_LIMITS.amountMinor) return `The one-off payment can be at most ${money(TERM_LIMITS.amountMinor, d.currency)}.`;
  if (share !== null && !(Number.isInteger(share) && share >= 1 && share <= 100)) return "The share of the credit is a whole number between 1 and 100.";
  if (!revenue && share === null) return "Say what share of the credit the originator gets.";
  return { revenue_share_pct: revenue ? pct : 0, years: revenue ? years : 5, cap_minor: revenue ? cap : null, credit: revenue ? d.credit || share !== null : true,
    credit_share_pct: share, amount_minor: amount || null, currency: d.currency, note: d.note.trim() };
}

/** Terms in sentences. */
export function termLines(t?: IdeaTerms | null): string[] {
  if (!t) return [];
  const cur = t.currency ?? "USD";
  const out: string[] = [];
  if (t.revenue_share_pct) out.push(`${t.revenue_share_pct}% of net revenue to the originator for ${t.years} year${t.years === 1 ? "" : "s"} from the first revenue${t.cap_minor ? `, at most ${money(t.cap_minor, cur)} in total` : ", with no cap"}`);
  if (t.credit_share_pct) out.push(`${t.credit_share_pct}% of the credit for the result to the originator`);
  else if (t.credit !== false) out.push("The originator is named as the source of the idea");
  out.push(t.amount_minor ? `A one-off payment of ${money(t.amount_minor, cur)} from the builder` : "No one-off payment");
  if (t.note) out.push(t.note);
  return out;
}
export function TermsList({ terms, label = "Terms" }: { terms?: IdeaTerms | null; label?: string }) {
  return <ul aria-label={label} style={{ margin: 0, paddingLeft: 18 }}>{termLines(terms).map((l, i) => <li key={i} style={{ overflowWrap: "anywhere" }}>{l}</li>)}</ul>;
}

export function useTerms(t?: IdeaTerms | null) {
  const [draft, setDraft] = useState(() => draftOf(t));
  return { draft, set: (p: Partial<TermsDraft>) => setDraft((d) => ({ ...d, ...p })), read: () => readTerms(draft) };
}

export function TermsFields({ draft: d, set, idp = "tm" }: { draft: TermsDraft; set: (p: Partial<TermsDraft>) => void; idp?: string }) {
  const deals = isEnabled(useFeatures().data, "escrow");
  return (
    <div className="stack">
      <fieldset className="field" style={{ border: 0, padding: 0, margin: 0 }}>
        <legend>What the originator gets if it is built</legend>
        <label className="check"><input type="radio" name={`${idp}-mode`} checked={d.mode === "revenue"} onChange={() => set({ mode: "revenue" })} /> <span>A share of the net revenue, and credit</span></label>
        <label className="check"><input type="radio" name={`${idp}-mode`} checked={d.mode === "credit"} onChange={() => set({ mode: "credit" })} /> <span>An agreed share of the credit, no money from revenue</span></label>
      </fieldset>
      {d.mode === "revenue" && (
        <>
          <div className="deal-stars">
            <div className="field"><label htmlFor={`${idp}-pct`}>Share, in %</label><input id={`${idp}-pct`} inputMode="decimal" value={d.pct} onChange={(e) => set({ pct: e.target.value })} /></div>
            <div className="field"><label htmlFor={`${idp}-years`}>For how many years</label><input id={`${idp}-years`} inputMode="numeric" value={d.years} onChange={(e) => set({ years: e.target.value })} /></div>
          </div>
          <div className="field"><label htmlFor={`${idp}-cap`}>Cap on the total, in {d.currency} (optional)</label><input id={`${idp}-cap`} inputMode="decimal" placeholder="No cap" value={d.cap} onChange={(e) => set({ cap: e.target.value })} /></div>
          <label className="check"><input type="checkbox" checked={d.credit} onChange={(e) => set({ credit: e.target.checked })} /> <span>Name the originator as the source of the idea</span></label>
        </>)}
      {d.mode === "credit" && (
        <div className="field"><label htmlFor={`${idp}-share`}>Originator&apos;s share of the credit, in %</label><input id={`${idp}-share`} inputMode="numeric" value={d.share} onChange={(e) => set({ share: e.target.value })} />
          <span className="hint">When everyone&apos;s credit for the result adds up to 100.</span></div>)}
      <MoneyField id={`${idp}-amount`} label="One-off payment from the builder (optional)" value={d.amount} onChange={(amount) => set({ amount })} currency={d.currency} onCurrency={(currency) => set({ currency })}
        currencies={TERM_LIMITS.currencies} hint={deals ? "Paid once through a Deal Card after both have signed. Leave it empty for none." : "Payments are not open on Agora yet. What you agree here can be paid later. Leave it empty for none."} />
      <div className="field"><label htmlFor={`${idp}-note`}>Anything else you agree (optional)</label><textarea id={`${idp}-note`} rows={2} maxLength={500} value={d.note} onChange={(e) => set({ note: e.target.value })} />
        <span className="hint">Both sides read this before signing, so do not describe the sealed idea here. Equity and shares are not possible.</span></div>
    </div>
  );
}
