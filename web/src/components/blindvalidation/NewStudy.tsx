"use client";
import { useId, useState } from "react";
import { blindValidation, type Study } from "@/lib/api/blindvalidation";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { Select } from "@/components/kit";
import { Check, SendForm, TextField, toMinor } from "@/components/trust/parts";
import { endOfDay } from "./words";

/** Tomorrow and the last allowed day, as values of a date input in the member's own time zone. */
export const dateValue = (days: number): string => {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

export function DateField({ label, value, onChange, min, max, hint, required = false }: {
  label: string; value: string; onChange: (v: string) => void; min: string; max: string; hint?: string; required?: boolean;
}) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}{!required && " (optional)"}</label>
      <input id={id} type="date" value={value} min={min} max={max} required={required} aria-describedby={hint ? `${id}-h` : undefined} onChange={(e) => onChange(e.target.value)} />
      {hint && <p id={`${id}-h`} className="hint">{hint}</p>}
    </div>
  );
}

export function NewStudy({ onCreated }: { onCreated: (s: Study) => void }) {
  const opts = useApi(() => blindValidation.options(), []);
  const cur = useId();
  const [title, setTitle] = useState("");
  const [field, setField] = useState("");
  const [price, setPrice] = useState("");
  const [currency, setCurrency] = useState("USD");
  const [due, setDue] = useState("");
  const [agree, setAgree] = useState(false);
  return (
    <Async state={opts} skeleton="card" skeletonCount={1}>
      {(o) => (
        <SendForm label="New study" submit="Create the study" busyLabel="Creating…" onSend={async () => {
          const price_minor = o.paid_available ? toMinor(price) : 0;
          if (price_minor === null) throw new Error("Write the price as a number, for example 120 or 99.50.");
          onCreated(await blindValidation.create({ title: title.trim(), field: field.trim(), price_minor, currency, agree_publication: true, ...(due ? { result_deadline: endOfDay(due) } : {}) }));
        }}>
          <TextField label="Question" value={title} onChange={setTitle} max={200} hint="Everybody sees this, the lab too. Ask the question, do not hint at the answer you expect." placeholder="Does freezing change the activity of enzyme X?" />
          <TextField label="Field" value={field} onChange={setField} max={100} required={false} />
          {o.paid_available ? (
            <div className="row" style={{ alignItems: "flex-end" }}>
              <div style={{ flex: 1, minWidth: 140 }}><TextField label="Price for the lab" value={price} onChange={setPrice} required={false} inputMode="decimal" placeholder="0" /></div>
              <div className="field" style={{ width: 110 }}><label htmlFor={cur}>Currency</label><Select id={cur} value={currency} onChange={setCurrency} options={o.currencies.map((c) => ({ value: c, label: c }))} /></div>
            </div>) : <p className="notice" role="note">Studies are unpaid for now: payments are not switched on here.</p>}
          {o.paid_available && <p className="muted small">{o.payment_rule} Leave it empty for an unpaid study.</p>}
          <DateField label="Result due" value={due} onChange={setDue} min={dateValue(1)} max={dateValue(o.max_result_days - 1)} hint={`Without a date, the lab has ${o.default_result_days} days from the moment you both agree on the protocol.`} />
          <Check checked={agree} onChange={setAgree}>I agree that the outcome is published with both names, whatever it is. I cannot stop it later.</Check>
        </SendForm>)}
    </Async>
  );
}
