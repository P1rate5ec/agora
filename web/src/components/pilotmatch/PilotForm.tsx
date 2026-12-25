"use client";
import { useState, type FormEvent } from "react";
import { Select } from "@/components/kit";
import { errText } from "@/components/missingpiece/common";
import { pilotmatch, type Evaluation, type MakerPilot, type PilotIn } from "@/lib/api/pilotmatch";
import { useApi } from "@/lib/useApi";
import { EVALUATION_LABELS } from "./Terms";

const day = (iso?: string | null) => (iso ? iso.slice(0, 10) : "");
const MAX_PAY = 100_000;

/** Create a pilot, or change a draft. Once labs are asked, the terms are fixed. */
export function PilotForm({ editing, onDone, onCancel }: { editing?: MakerPilot; onDone: (p: MakerPilot) => void; onCancel: () => void }) {
  const options = useApi(() => pilotmatch.options(), []);
  const canPay = options.data?.payment_available ?? false;
  const [f, setF] = useState({
    title: editing?.title ?? "", tool: editing?.tool_description ?? "", field: editing?.field ?? "", method: editing?.method ?? "",
    requirements: editing?.requirements ?? "", time: editing?.time_needed ?? "", support: editing?.offers.support ?? "",
    free: editing ? Boolean(editing.offers.free_access) : true, coauthor: Boolean(editing?.offers.coauthorship),
    pay: editing?.offers.payment_minor ? String(editing.offers.payment_minor / 100) : "",
    data: editing?.data_terms.where_data_stays ?? "", evaluation: (editing?.data_terms.evaluation ?? "none") as Evaluation,
    labs: String(editing?.target_labs ?? 3), from: day(editing?.window_start), to: day(editing?.window_end),
  });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  async function submit(e: FormEvent) {
    e.preventDefault();
    const pay = canPay && f.pay.trim() ? Math.round(Number(f.pay) * 100) : 0;
    const labs = Number(f.labs);
    if (!f.title.trim() || !f.tool.trim()) return setErr("Give your tool a name and say what it does.");
    if (!f.data.trim()) return setErr("Say where the lab's data stays. Labs ask this first.");
    if (!Number.isFinite(pay) || pay < 0 || pay > MAX_PAY * 100) return setErr("Payment must be between 0 and 100,000 dollars.");
    if (!Number.isInteger(labs) || labs < 1 || labs > 20) return setErr("Choose 1 to 20 labs.");
    if (f.from && f.to && f.to < f.from) return setErr("The end must be after the start.");
    const body: PilotIn = {
      title: f.title.trim(), tool_description: f.tool.trim(), field: f.field.trim(), method: f.method.trim(), requirements: f.requirements.trim(), time_needed: f.time.trim(),
      offers: { free_access: f.free, coauthorship: f.coauthor, payment_minor: pay, support: f.support.trim() },
      data_terms: { where_data_stays: f.data.trim(), evaluation: f.evaluation }, target_labs: labs,
      window_start: f.from ? new Date(`${f.from}T00:00:00Z`).toISOString() : null, window_end: f.to ? new Date(`${f.to}T23:59:59Z`).toISOString() : null,
    };
    setBusy(true); setErr(null);
    try {
      onDone(await (editing ? pilotmatch.update(editing.id, body) : pilotmatch.create(body)));
    } catch (ex) {
      setErr(errText(ex, "That did not save. Try again."));
      setBusy(false);
    }
  }
  return (
    <form className="mp-form" onSubmit={submit} aria-label={editing ? "Change the pilot" : "Offer a tool"} noValidate>
      <div className="field"><label htmlFor="pm-title">Name of the tool</label><input id="pm-title" value={f.title} maxLength={300} required onChange={set("title")} /></div>
      <div className="field"><label htmlFor="pm-tool">What does it do?</label>
        <textarea id="pm-tool" rows={4} value={f.tool} maxLength={5000} required onChange={set("tool")} aria-describedby="pm-tool-h" />
        <span className="hint" id="pm-tool-h">Plain words. We compare this with what each lab works on.</span></div>
      <div className="mp-two">
        <div className="field"><label htmlFor="pm-field">Field</label><input id="pm-field" value={f.field} maxLength={200} onChange={set("field")} placeholder="Ecology" /></div>
        <div className="field"><label htmlFor="pm-method">Method</label><input id="pm-method" value={f.method} maxLength={200} onChange={set("method")} placeholder="Remote sensing" /></div>
      </div>
      <div className="field"><label htmlFor="pm-req">What must the lab have or do?</label><textarea id="pm-req" rows={3} value={f.requirements} maxLength={3000} onChange={set("requirements")} /></div>
      <div className="mp-two">
        <div className="field"><label htmlFor="pm-time">How much time does it take?</label><input id="pm-time" value={f.time} maxLength={200} onChange={set("time")} placeholder="2 hours a week for 6 weeks" /></div>
        <div className="field"><label htmlFor="pm-labs">How many labs do you want?</label><input id="pm-labs" type="number" min={1} max={20} step={1} value={f.labs} onChange={set("labs")} /></div>
        <div className="field"><label htmlFor="pm-from">Start (optional)</label><input id="pm-from" type="date" value={f.from} onChange={set("from")} /></div>
        <div className="field"><label htmlFor="pm-to">End (optional)</label><input id="pm-to" type="date" value={f.to} onChange={set("to")} /></div>
      </div>
      <fieldset className="field"><legend>What does the lab get?</legend>
        <label className="check"><input type="checkbox" checked={f.free} onChange={(e) => setF({ ...f, free: e.target.checked })} /> Free access to the tool</label>
        <label className="check"><input type="checkbox" checked={f.coauthor} onChange={(e) => setF({ ...f, coauthor: e.target.checked })} /> Co-authorship, if there is a paper</label>
        <div className="mp-two">
          <div className="field"><label htmlFor="pm-support">Support</label><input id="pm-support" value={f.support} maxLength={500} onChange={set("support")} placeholder="A weekly call" /></div>
          <div className="field"><label htmlFor="pm-pay">Payment per lab (US dollars)</label>
            <input id="pm-pay" type="number" min={0} max={MAX_PAY} step="0.01" value={canPay ? f.pay : ""} disabled={!canPay} onChange={set("pay")} aria-describedby="pm-pay-h" />
            <span className="hint" id="pm-pay-h">{canPay ? "Set up as a deal both sides sign. For members 18 or older." : "Payment is not available yet."}</span></div>
        </div>
      </fieldset>
      <div className="field"><label htmlFor="pm-data">Where does the lab&apos;s data stay?</label>
        <textarea id="pm-data" rows={3} value={f.data} maxLength={1000} required onChange={set("data")} placeholder="On your own computers. We only see error reports." /></div>
      <div className="field"><label htmlFor="pm-eval">How are results judged?</label>
        <Select id="pm-eval" value={f.evaluation} onChange={(v) => setF({ ...f, evaluation: v as Evaluation })}
          options={(options.data?.evaluations ?? ["none"]).map((v) => ({ value: v, label: EVALUATION_LABELS[v] ?? "Another way" }))} /></div>
      {err && <p className="mp-err" role="alert">{err}</p>}
      <div className="mp-acts"><button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Saving…" : "Save draft"}</button>
        <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button></div>
      <p className="small muted">Nobody sees a draft. You look for labs in the next step.</p>
    </form>
  );
}
