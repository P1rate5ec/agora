"use client";
import Link from "next/link";
import { useState } from "react";
import { ConfirmButton } from "@/components/Confirm";
import { Select } from "@/components/kit/Select";
import { Choices, ErrorLine, Field, State, useAct } from "@/components/evidence/parts";
import s from "@/components/evidence/evidence.module.css";
import { ITEM_LABEL, titles, type Edge, type Licence, type Title, type TitleKind } from "@/lib/api/ipregistry";
import { useApi } from "@/lib/useApi";
import { licenceName } from "./words";

const web = (u: string | undefined) => (u && /^https?:\/\//.test(u) ? u : null);

function Source({ e, t, onChange }: { e: Edge; t: Title; onChange: () => void }) {
  const { error, run } = useAct();
  const name = e.parent?.title ?? e.external?.name ?? e.external?.url ?? "A source";
  const url = web(e.external?.url);
  return (
    <li className="stack" style={{ gap: 4 }}>
      <strong>{e.parent?.visible && e.parent_title_id ? <Link href={`/ip-registry/titles/${encodeURIComponent(e.parent_title_id)}`}>{name}</Link> : url ? <a href={url} target="_blank" rel="noreferrer nofollow ugc">{name}</a> : name}</strong>
      <span className={s.meta}>{e.parent ? "On Agora, with its own terms" : `Licence: ${licenceName(e.licence)}`}{e.has_consent_record ? " · consent record linked" : ""}</span>
      {e.evidence.filter((x) => web(x)).map((x) => <a key={x} className="small" href={x} target="_blank" rel="noreferrer nofollow ugc">Evidence</a>)}
      <ErrorLine text={error} />
      {t.is_owner && <div><ConfirmButton label={<>Remove<span className="sr-only"> {name}</span></>} className="btn-sm" question="Remove it? The history still shows that it was once declared." yesLabel="Remove" onConfirm={async () => { if (await run(() => titles.removeSource(t.id, e.id), "Removed")) onChange(); }} /></div>}
    </li>
  );
}

export function Sources({ t, onAdd, onChange }: { t: Title; onAdd: () => void; onChange: () => void }) {
  return (
    <section className="card stack" aria-label="Built from">
      <h2 className="flush">Built from</h2>
      {t.derived_from.length ? <ul className={s.timeline}>{t.derived_from.map((e) => <Source key={e.id} e={e} t={t} onChange={onChange} />)}</ul>
        : <State tone="quiet" k="question">Nothing declared. If it uses other data, code or models, list them here.</State>}
      {t.is_owner && <div><button type="button" className="btn btn-sm" onClick={onAdd}>Add a source</button></div>}
    </section>
  );
}

/** Another item on Agora, picked by name, or something from outside. */
export function SourceForm({ t, done, licences }: { t: Title; done: (note: string) => void; licences: Record<string, Licence> }) {
  const [where, setWhere] = useState<"outside" | "agora">("outside");
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [kind, setKind] = useState<TitleKind>("dataset");
  const [licence, setLicence] = useState("");
  const [consent, setConsent] = useState("");
  const [proof, setProof] = useState("");
  const [parent, setParent] = useState("");
  const { busy, error, setError, run } = useAct();
  const choices = useApi(async () => { const [a, b] = await Promise.all([titles.mine(), titles.browse({ limit: 100 })]); return [...new Map([...a.titles, ...b.titles].map((x) => [x.id, x])).values()].filter((x) => x.id !== t.id && !t.derived_from.some((e) => e.parent_title_id === x.id)); }, [t.id]);
  return (
    <form className="stack" aria-label="Add a source" noValidate onSubmit={(e) => {
      e.preventDefault();
      if (where === "agora" ? !parent : !name.trim()) return setError(where === "agora" ? "Choose the item." : "Name the source.");
      const more = { consent_ref: consent.trim() || null, evidence: proof.split(/\s+/).filter(Boolean) };
      void run(async () => { await titles.addSource(t.id, where === "agora" ? { parent_title_id: parent, ...more } : { external: { name: name.trim(), url: url.trim(), kind }, licence: licence || null, ...more }); done("Source added"); });
    }}>
      <Choices legend="Where is it?" name="src-where" value={where} onChange={setWhere} options={[{ value: "outside", label: "Somewhere else", hint: "A dataset, package or model from the web, for example." }, { value: "agora", label: "Registered on Agora", hint: "Its terms are read from its own page." }]} />
      {where === "agora" ? <Field id="src-p" label="Item"><Select id="src-p" value={parent} onChange={setParent} disabled={!choices.data?.length} placeholder={choices.data && !choices.data.length ? "No other title you can see" : "Choose…"} options={(choices.data ?? []).map((x) => ({ value: x.id, label: `${x.title} (${x.is_creator ? "yours" : x.created_by_name})` }))} /></Field>
        : <><Field id="src-n" label="Name"><input id="src-n" type="text" maxLength={300} value={name} onChange={(e) => setName(e.target.value)} /></Field>
            <Field id="src-u" label="Web address (optional)"><input id="src-u" type="url" maxLength={2000} placeholder="https://" value={url} onChange={(e) => setUrl(e.target.value)} /></Field>
            <div className={s.two}><Field id="src-k" label="Kind"><Select id="src-k" value={kind} onChange={(v) => setKind(v as TitleKind)} options={(["dataset", "model", "code", "analysis"] as TitleKind[]).map((k) => ({ value: k, label: ITEM_LABEL[k] }))} /></Field>
              <Field id="src-l" label="Its licence"><Select id="src-l" value={licence} onChange={setLicence} options={[{ value: "", label: "I do not know" }, ...Object.keys(licences).map((k) => ({ value: k, label: licenceName(k) }))]} /></Field></div></>}
      <Field id="src-c" label="Consent or ethics record (optional)" hint="If the data is about people: where the consent is recorded, for example an approval number. Outsiders only see that one is linked."><input id="src-c" type="text" maxLength={300} value={consent} onChange={(e) => setConsent(e.target.value)} aria-describedby="src-c-hint" /></Field>
      <Field id="src-e" label="Links that show it (optional)" hint="One per line."><textarea id="src-e" rows={2} value={proof} onChange={(e) => setProof(e.target.value)} aria-describedby="src-e-hint" /></Field>
      <ErrorLine text={error} />
      <div><button className="btn btn-primary" disabled={busy}>Add source</button></div>
    </form>
  );
}
