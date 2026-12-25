"use client";
import { useState } from "react";
import { SwitchRow } from "@/components/kit/Controls";
import { Select } from "@/components/kit/Select";
import { Choices, ErrorLine, Field, useAct } from "@/components/evidence/parts";
import { Async, EmptyState } from "@/components/ui";
import { cleantitle, type Purpose, type Report } from "@/lib/api/cleantitle";
import { titles } from "@/lib/api/ipregistry";
import { useApi } from "@/lib/useApi";

const day = () => new Date().toISOString().slice(0, 10);

/** Titles I can see, mine first. `extra` is one opened from its own page (it may not be in either list). */
function useItems(extra?: string) {
  return useApi(async () => {
    const [mine, open, one] = await Promise.all([titles.mine(), titles.browse({ limit: 100 }), extra ? titles.get(extra).catch(() => null) : null]);
    const all = new Map([...(one ? [one] : []), ...mine.titles, ...open.titles].map((t) => [t.id, t]));
    return [...all.values()].map((t) => ({ value: t.id, label: `${t.title} (${t.is_creator ? "yours" : t.created_by_name})` }));
  }, [extra ?? ""]);
}

export function CheckForm({ item, again, onDone }: { item?: string; again?: Report; onDone: (r: Report) => void }) {
  const items = useItems(again?.item_id ?? item);
  const [id, setId] = useState(again?.item_id ?? item ?? "");
  const [purpose, setPurpose] = useState<Purpose>(again?.intended_use.purpose ?? "commercial");
  const [field, setField] = useState(again?.intended_use.field ?? "");
  const [on, setOn] = useState("");
  const [changes, setChanges] = useState(again?.intended_use.derivative ?? true);
  const { busy, error, setError, run } = useAct();
  return (
    <Async state={items} empty={(d) => !d.length} emptyState={<EmptyState k="clean" title="No title to check yet" text="Clean Title reads what a title in the IP registry says it was built from. Register one first, or ask the owner to let you see theirs." actions={[{ label: "Open the IP registry", href: "/ip-registry" }]} />}>
      {(list) => (
        <form className="card stack" aria-label="Check an item" noValidate onSubmit={(e) => { e.preventDefault(); if (!list.some((x) => x.value === id)) return setError("Choose the item."); void run(async () => onDone(await cleantitle.check({ item_id: id, purpose, field: field.trim() || undefined, on: on || undefined, derivative: changes }))); }}>
          <Field id="ct-item" label="What do you want to check?"><Select id="ct-item" value={id} onChange={setId} options={list} /></Field>
          <Choices legend="What do you want to do with it?" name="ct-use" value={purpose} onChange={setPurpose} options={[
            { value: "commercial", label: "Use it commercially", hint: "Sell it, license it, or use it inside a product." },
            { value: "research", label: "Use it for research", hint: "Without selling anything." },
            { value: "redistribution", label: "Pass it on", hint: "Publish it or give copies to others." }]} />
          <Field id="ct-field" label="In which field? (optional)" hint="Some terms allow only one field, such as plant breeding."><input id="ct-field" type="text" maxLength={300} value={field} onChange={(e) => setField(e.target.value)} aria-describedby="ct-field-hint" /></Field>
          <Field id="ct-on" label="From when? (optional)" hint="Terms can end. Today if you leave it empty."><input id="ct-on" type="date" min={day()} value={on} onChange={(e) => setOn(e.target.value)} aria-describedby="ct-on-hint" /></Field>
          <SwitchRow label="I will change it or build on it" checked={changes} onChange={(e) => setChanges(e.target.checked)} />
          <ErrorLine text={error} />
          <div><button className="btn btn-primary" disabled={busy}>{busy ? "Checking…" : "Check"}</button></div>
          <p className="small muted flush">Agora reads what was declared. It cannot find sources nobody declared, or tell whether a declaration is true.</p>
        </form>)}
    </Async>
  );
}
