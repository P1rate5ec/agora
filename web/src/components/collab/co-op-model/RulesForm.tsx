"use client";
import { useId } from "react";
import { Select } from "@/components/kit/Select";
import type { Basis, Licence, Rulebook } from "./client";
import { LICENCES, parsePercent, percent } from "./words";

export interface RulesDraft { rules: Rulebook; days: string; reserve: string }
export const draftOf = (r: Rulebook): RulesDraft => ({
  rules: r, days: String(r.exit.notice_days), reserve: percent(r.revenue_split_bps.reserve).slice(0, -1),
});
/** The rulebook to send, or a sentence that says what is wrong. */
export function readDraft(d: RulesDraft): Rulebook | string {
  const days = /^\d{1,3}$/.test(d.days.trim()) ? Number(d.days) : -1;
  const reserve = parsePercent(d.reserve);
  if (days < 0 || days > 365) return "Notice must be a whole number of days from 0 to 365.";
  if (reserve === null) return "The part kept back must be a percentage from 0 to 100.";
  if (d.rules.licence === "custom" && !d.rules.licence_text.trim()) return "Write down the terms of your own licence.";
  const { voting_weights, ownership_basis, exit, licence, licence_text } = d.rules;
  return {
    voting_weights, ownership_basis, licence, licence_text: licence_text.trim(),
    exit: { notice_days: days, data_policy: exit.data_policy, retain_released_shares: exit.retain_released_shares },
    revenue_split_bps: { reserve },
  };
}

/** The rules of a co-op as questions. Used to found one and to propose a change. */
export function RulesFields({ value, onChange }: { value: RulesDraft; onChange: (d: RulesDraft) => void }) {
  const id = useId();
  const local = value.rules;
  const setLocal = (r: Partial<Rulebook>) => onChange({ ...value, rules: { ...local, ...r } });
  return (
    <div className="stack">
      <div className="field"><label htmlFor={`${id}-votes`}>How votes count</label>
        <Select id={`${id}-votes`} value={local.voting_weights} onChange={(v) => setLocal({ voting_weights: v as Basis })}
          options={[{ value: "equal", label: "Every group has one vote" }, { value: "contribution", label: "By the number of checked records a group brought" }]} />
      </div>
      <div className="field"><label htmlFor={`${id}-own`}>Who owns a trained model</label>
        <Select id={`${id}-own`} value={local.ownership_basis} onChange={(v) => setLocal({ ownership_basis: v as Basis })}
          options={[{ value: "contribution", label: "Shares follow the records each group had in the round" }, { value: "equal", label: "Equal shares for the groups with data in the round" }]} />
      </div>
      <div className="field"><label htmlFor={`${id}-days`}>Days of notice before a group is out</label>
        <input id={`${id}-days`} type="text" inputMode="numeric" value={value.days} onChange={(e) => onChange({ ...value, days: e.target.value })} /></div>
      <div className="field"><label htmlFor={`${id}-policy`}>Data of a group that leaves</label>
        <Select id={`${id}-policy`} value={local.exit.data_policy}
          onChange={(v) => setLocal({ exit: { ...local.exit, data_policy: v as Rulebook["exit"]["data_policy"] } })}
          options={[{ value: "exclude_from_future", label: "Not used in new rounds" }, { value: "purge_request", label: "Not used, and the others must confirm they deleted copies" }]} />
        <span className="hint">A model that was already trained keeps what it learned. Leaving cannot undo that.</span>
      </div>
      <label className="check"><input type="checkbox" checked={local.exit.retain_released_shares}
        onChange={(e) => setLocal({ exit: { ...local.exit, retain_released_shares: e.target.checked } })} /> A group that left keeps its share of released models</label>
      <div className="field"><label htmlFor={`${id}-lic`}>Licence of released models</label>
        <Select id={`${id}-lic`} value={local.licence} onChange={(v) => setLocal({ licence: v as Licence })} options={LICENCES} />
        <span className="hint">Each group must be allowed to share its data under this licence.</span></div>
      <div className="field"><label htmlFor={`${id}-terms`}>{local.licence === "custom" ? "Your terms" : "Notes to the licence (optional)"}</label>
        <textarea id={`${id}-terms`} rows={3} maxLength={4000} value={local.licence_text} onChange={(e) => setLocal({ licence_text: e.target.value })} /></div>
      <div className="field"><label htmlFor={`${id}-res`}>Percent of income the co-op keeps back</label>
        <input id={`${id}-res`} type="text" inputMode="decimal" value={value.reserve} onChange={(e) => onChange({ ...value, reserve: e.target.value })} /></div>
    </div>
  );
}
