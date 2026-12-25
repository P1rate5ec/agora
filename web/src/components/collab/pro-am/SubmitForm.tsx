"use client";
import { useState, type FormEvent } from "react";
import { Select } from "@/components/kit/Select";
import { fieldOrder, proam, type DataFormat } from "@/lib/api/proam";
import { Field, Problem, useAction } from "./common";

/** One input per field the researcher asked for. Only those fields (and a coarse region) are sent. */
export function SubmitForm({ claimId, format, onSent }: { claimId: string; format: DataFormat; onSent: () => void }) {
  const names = fieldOrder(format);
  const [values, setValues] = useState<Record<string, string>>({});
  const [notes, setNotes] = useState("");
  const [links, setLinks] = useState<string[]>([""]);
  const act = useAction();
  const set = (name: string, v: string) => setValues((old) => ({ ...old, [name]: v }));

  async function send(ev: FormEvent) {
    ev.preventDefault();
    const metadata: Record<string, unknown> = {};
    for (const name of names) {
      const raw = (values[name] ?? "").trim();
      if (!raw) continue;
      const type = format.fields[name]!.type;
      metadata[name] = type === "number" || type === "integer" ? Number(raw) : type === "boolean" ? raw === "yes" : raw;
    }
    if (await act.run(() => proam.submit(claimId, metadata, notes.trim(), links.map((l) => l.trim()).filter(Boolean)))) onSent();
  }

  return (
    <form className="stack" aria-label="Send your data" onSubmit={send}>
      <p className="notice" role="note">Give places only as a country, province or city. Photos often carry the GPS position where they were taken: remove it before you share a link.</p>
      {names.map((name, i) => {
        const f = format.fields[name]!;
        const id = `m-${claimId}-${i}`;
        const label = `${name}${f.unit ? ` (${f.unit})` : ""}${f.required === false ? " (optional)" : ""}`;
        const required = f.required !== false;
        return (
          <Field key={name} id={id} label={label}>
            {f.type === "enum" || f.type === "boolean" ? (
              <Select id={id} value={values[name] ?? ""} onChange={(v) => set(name, v)} required={required}
                options={[{ value: "", label: "Choose…" }, ...(f.type === "boolean" ? ["yes", "no"] : f.values ?? []).map((v) => ({ value: v, label: v }))]} />
            ) : (
              <input id={id} required={required} value={values[name] ?? ""} onChange={(ev) => set(name, ev.target.value)} maxLength={500}
                type={f.type === "string" ? "text" : "number"} step={f.type === "integer" ? 1 : "any"} min={f.min} max={f.max} />
            )}
          </Field>
        );
      })}
      <Field id={`n-${claimId}`} label="Notes (optional)">
        <textarea id={`n-${claimId}`} maxLength={3000} value={notes} onChange={(ev) => setNotes(ev.target.value)} />
      </Field>
      {links.map((l, i) => (
        <Field key={i} id={`l-${claimId}-${i}`} label={`Link to files ${i + 1} (optional, https)`}>
          <input id={`l-${claimId}-${i}`} type="url" pattern="https://.*" value={l} maxLength={499}
            onChange={(ev) => setLinks(links.map((x, j) => (j === i ? ev.target.value : x)))} />
        </Field>
      ))}
      {links.length < 10 && <button type="button" className="btn btn-sm btn-ghost" onClick={() => setLinks([...links, ""])}>Add another link</button>}
      <Problem error={act.error} />
      <div className="row"><button type="submit" className="btn btn-primary" disabled={act.busy}>{act.busy ? "Sending…" : "Send to the researcher"}</button></div>
    </form>
  );
}
