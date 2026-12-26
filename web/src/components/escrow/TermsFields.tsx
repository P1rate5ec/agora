"use client";
// The terms of a deal as a form: used to write a new deal and to suggest a change. Sums are checked while typing.
import { useId } from "react";
import type { DealOptions } from "@/lib/api/escrow";
import { sha256Hex } from "@/lib/browserCrypto";
import { Select } from "@/components/kit";
import { OwnershipFields } from "./Ownership";
import { Text } from "./parts";
import { blankStep, sumOf, today, type StepDraft, type TermsDraft } from "./termsDraft";
import { CONDITIONS, feeOf, minorText, money, percent, toMinor } from "./words";

const PURPOSE: Record<string, string> = { analysis: "Analysis", dataset: "Dataset", hire: "Work for hire", replication_bounty: "Replication", workspace: "Workspace", other: "Something else" };

export function TermsFields({ t, set, options, bitcoin, group, seller = false, sellerId }: {
  t: TermsDraft; set: (t: TermsDraft) => void; options?: DealOptions; bitcoin: boolean; /** Paid from a group's wallet. */ group?: boolean;
  /** Who writes: the seller picks the works whose ownership changes hands. */ seller?: boolean; sellerId?: string;
}) {
  const id = useId();
  const put = <K extends keyof TermsDraft>(k: K, v: TermsDraft[K]) => set({ ...t, [k]: v });
  const step = (i: number, s: Partial<StepDraft>) => put("steps", t.steps.map((x, j) => (j === i ? { ...x, ...s } : x)));
  const sum = sumOf(t), total = toMinor(t.total, t.currency), many = t.steps.length > 1;
  const bps = options?.fee_bps ?? 300, fee = feeOf(sum, bps);
  const off = many && total !== null && total !== sum;
  const max = options?.max_milestones ?? 50;
  /** The last step takes what is left of the agreed total. */
  function fit() {
    const last = t.steps.length - 1;
    const rest = (total ?? 0) - (sum - (toMinor(t.steps[last]!.amount, t.currency) ?? 0));
    if (rest > 0) step(last, { amount: minorText(rest, t.currency) });
  }
  return (
    <>
      <div className="field"><label htmlFor={`${id}-t`}>Title</label>
        <input id={`${id}-t`} type="text" maxLength={200} required value={t.title} onChange={(e) => put("title", e.target.value)} placeholder="Re-analysis of the soil core data" /></div>
      <Text label="What is delivered" value={t.deliverable} onChange={(v) => put("deliverable", v)} required
        hint="Write it so that a third person could check it: which files, which results, which quality." />
      <div className="esc-two">
        <div className="field"><label htmlFor={`${id}-p`}>Kind of work</label>
          <Select id={`${id}-p`} value={t.purpose} onChange={(v) => put("purpose", v)} options={(options?.purposes ?? Object.keys(PURPOSE)).map((p) => ({ value: p, label: PURPOSE[p] ?? p }))} /></div>
        {!bitcoin && <div className="field"><label htmlFor={`${id}-c`}>Currency</label>
          <Select id={`${id}-c`} value={t.currency} onChange={(v) => put("currency", v)} options={(options?.card_currencies ?? ["USD", "EUR", "GBP"]).map((c) => ({ value: c, label: c }))} /></div>}
      </div>

      <fieldset className="esc-ms"><legend>Price and steps</legend>
        <p className="small muted flush">{many ? "Each step is delivered, accepted and paid on its own." : "One step: everything is delivered and paid at once. Add steps to pay in parts."}</p>
        {t.steps.map((s, i) => <Step key={s.key} s={s} i={i} t={t} many={many} id={`${id}-s${i}`} change={(x) => step(i, x)}
          remove={() => { const rest = t.steps.filter((_, j) => j !== i); set({ ...t, steps: rest, total: rest.length === 1 ? "" : t.total }); }} />)}
        <div className="row"><button type="button" className="btn btn-sm" disabled={t.steps.length >= max} onClick={() => put("steps", [...t.steps, blankStep()])}>Add a step</button>
          {t.steps.length >= max && <span className="small muted">{max} steps is the most a deal can have.</span>}</div>
        {many && (
          <div className="field"><label htmlFor={`${id}-tot`}>Agreed total in {t.currency} (optional, to check the sum)</label>
            <input id={`${id}-tot`} type="text" inputMode="decimal" autoComplete="off" value={t.total} aria-describedby={`${id}-sum`} onChange={(e) => put("total", e.target.value)} /></div>
        )}
        <dl className="esc-sum" id={`${id}-sum`} aria-live="polite">
          <div className="is-total"><dt>The buyer pays</dt><dd>{money(sum, t.currency)}</dd></div>
          <div><dt>Agora&apos;s fee ({percent(bps)}), paid by the seller</dt><dd>{money(fee, t.currency)}</dd></div>
          <div><dt>{bitcoin ? "The seller receives, less the network fee" : group ? "The seller receives" : "Left for the seller after the fee, before the card partner's own charges"}</dt><dd>{money(sum - fee, t.currency)}</dd></div>
        </dl>
        {off && <p role="alert" className="small alert alert-error">The steps add up to {money(sum, t.currency)}, the agreed total is {money(total!, t.currency)}: {money(Math.abs(total! - sum), t.currency)} {sum > total! ? "too much" : "is missing"}.{" "}
          {total! - sum + (toMinor(t.steps.at(-1)!.amount, t.currency) ?? 0) > 0 && <button type="button" className="btn btn-sm" onClick={fit}>Make the last step fit</button>}</p>}
      </fieldset>

      <fieldset className="esc-ms"><legend>Dates</legend>
        <div className="esc-two">
          <div className="field"><label htmlFor={`${id}-d`}>Deliver by (optional)</label>
            <input id={`${id}-d`} type="date" min={today()} value={t.date} onChange={(e) => put("date", e.target.value)} /></div>
          <div className="field"><label htmlFor={`${id}-g`}>Extra time after that date, in hours</label>
            <input id={`${id}-g`} type="number" min={0} max={2160} step={1} value={t.grace} onChange={(e) => put("grace", e.target.value)} /></div>
          <div className="field"><label htmlFor={`${id}-r`}>Time to review a delivery, in hours</label>
            <input id={`${id}-r`} type="number" min={1} max={2160} step={1} value={t.review} onChange={(e) => put("review", e.target.value)} /></div>
        </div>
        <p className="small muted flush">{t.date ? "What is not delivered by the date plus the extra time goes back to the buyer by itself." : "Without a date, an undelivered step stays open until both sides agree to stop it or a dispute is decided."} When the buyer does not answer a delivery within the review time, the seller is paid by itself. A dispute stops both clocks.</p>
      </fieldset>

      <Text label="Who may use the result, and how (licence)" value={t.licence} onChange={(v) => put("licence", v)} rows={2} max={4000} hint="For example: CC-BY-4.0, or the buyer may use it freely and the seller may publish the method." />
      {options?.title_transfer && !group && <OwnershipFields t={t} set={set} seller={seller} sellerId={sellerId} />}
      <div className="field"><label htmlFor={`${id}-e`}>Expertise an arbiter needs (optional)</label>
        <input id={`${id}-e`} type="text" value={t.expertise} onChange={(e) => put("expertise", e.target.value)} placeholder="statistics, soil science" />
        <span className="small muted">Separate with commas.</span></div>
    </>
  );
}

function Step({ s, i, t, many, id, change, remove }: { s: StepDraft; i: number; t: TermsDraft; many: boolean; id: string; change: (s: Partial<StepDraft>) => void; remove: () => void }) {
  const bad = !!s.amount.trim() && toMinor(s.amount, t.currency) === null;
  // referee and score checks come from other features: offered only where the deal already has one
  const kinds = Object.keys(CONDITIONS).filter((c) => !["referee_check", "score_threshold"].includes(c) || c === s.condition);
  const body = (
    <>
      <div className="esc-two">
        {many && <div className="field"><label htmlFor={`${id}-d`}>What is done in this step</label>
          <input id={`${id}-d`} type="text" maxLength={2000} value={s.description} onChange={(e) => change({ description: e.target.value })} /></div>}
        <div className="field"><label htmlFor={`${id}-a`}>Price in {t.currency}</label>
          <input id={`${id}-a`} type="text" inputMode="decimal" autoComplete="off" required value={s.amount} aria-invalid={bad || undefined} aria-describedby={bad ? `${id}-ae` : undefined}
            placeholder={t.currency === "BTC" ? "0.001" : "100.00"} onChange={(e) => change({ amount: e.target.value })} />
          {bad && <span id={`${id}-ae`} role="alert" className="small alert-error-text">Not an amount in {t.currency}.</span>}</div>
        <div className="field"><label htmlFor={`${id}-c`}>How it is accepted</label>
          <Select id={`${id}-c`} value={s.condition} onChange={(v) => change({ condition: v })} options={kinds.map((c) => ({ value: c, label: CONDITIONS[c]!.label }))} /></div>
      </div>
      <p className="small muted flush">{CONDITIONS[s.condition]?.hint}</p>
      {s.condition === "hash_match" && <div className="field"><label htmlFor={`${id}-f`}>The agreed file</label>
        <input id={`${id}-f`} type="file" onChange={async (e) => { const f = e.target.files?.[0]; if (f) change({ hash: await sha256Hex(f), fileName: f.name }); }} />
        <span className="small muted">{s.hash ? <>Fingerprint{s.fileName ? ` of ${s.fileName}` : ""}: <code className="esc-break">{s.hash}</code></> : "The file stays on your device; only its fingerprint goes into the deal."}</span></div>}
      {s.condition === "deadline" && <div className="field"><label htmlFor={`${id}-w`}>Deliver by</label>
        <input id={`${id}-w`} type="date" min={today()} value={s.date} onChange={(e) => change({ date: e.target.value })} /></div>}
      {(s.condition === "seal_unsealed" || s.condition === "score_threshold") && <div className="field"><label htmlFor={`${id}-x`}>{s.condition === "seal_unsealed" ? "Id of the sealed result" : "Score to reach"}</label>
        <input id={`${id}-x`} type="text" value={s.param} onChange={(e) => change({ param: e.target.value })} /></div>}
    </>
  );
  if (!many) return body;
  return (
    <div className="esc-step" role="group" aria-label={`Step ${i + 1}`}>
      <div className="esc-step-head"><strong>Step {i + 1}</strong><button type="button" className="btn btn-sm btn-ghost" aria-label={`Remove step ${i + 1}`} onClick={remove}>Remove</button></div>
      {body}
    </div>
  );
}
