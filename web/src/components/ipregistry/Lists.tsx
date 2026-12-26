"use client";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { Glyph } from "@/components/Glyph";
import { Select } from "@/components/kit/Select";
import { Async, EmptyState } from "@/components/ui";
import { ErrorLine, State, useAct } from "@/components/evidence/parts";
import s from "@/components/evidence/evidence.module.css";
import { ITEM_LABEL, VISIBILITY_LABEL, ipregistry, titles, type IpRecord, type Title } from "@/lib/api/ipregistry";
import { formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { ChangeCard } from "./Changes";

export function RecordRow({ r, h: H = "h3" }: { r: IpRecord; h?: "h2" | "h3" }) {
  return (
    <li className={`card ${s.item}`}><Glyph k={r.kind === "idea" ? "know" : "resources"} size="lg" />
      <div className={s.body}><H className={s.title}><Link href={`/ip-registry/records/${encodeURIComponent(r.id)}`}>{r.title}</Link></H>
        <p className={s.meta}>Record · {ITEM_LABEL[r.kind]} · {r.is_owner ? "yours" : r.owner_name} · {formatDay(r.created_at)}{r.is_owner ? ` · ${VISIBILITY_LABEL[r.visibility].toLowerCase()}` : ""}</p>
        {r.my_answer_needed ? <State tone="warn" k="consent">{r.owner_name} says you worked on it. Is that right?</State>
          : r.is_owner && r.waiting_contributors > 0 && <State tone="quiet" k="wait">{r.waiting_contributors} {r.waiting_contributors === 1 ? "person has" : "people have"} not answered yet</State>}</div></li>
  );
}
export function TitleState({ t }: { t: Title }) {
  return t.my_answer_needed ? <State tone="warn" k="consent">Needs your answer</State> : t.status === "disputed" ? <State tone="bad" k="dispute">Disputed</State>
    : t.status === "confirmed" ? <State tone="ok" k="done">Confirmed by everyone listed with an account</State> : <State tone="quiet" k="wait">Claimed, not confirmed by everyone</State>;
}
export function TitleRow({ t, h: H = "h3" }: { t: Title; h?: "h2" | "h3" }) {
  return (
    <li className={`card ${s.item}`}><Glyph k="right" size="lg" />
      <div className={s.body}><H className={s.title}><Link href={`/ip-registry/titles/${encodeURIComponent(t.id)}`}>{t.title}</Link></H>
        <p className={s.meta}>Title · {ITEM_LABEL[t.item_kind]} · {t.is_creator ? "made by you" : t.created_by_name} · {formatDay(t.created_at)}</p><TitleState t={t} /></div></li>
  );
}

export function Mine({ titlesOn, meId, onNew }: { titlesOn: boolean; meId: string; onNew: () => void }) {
  const state = useApi(async () => {
    const [a, b, c, d] = await Promise.all([ipregistry.records(), ipregistry.shared(), titlesOn ? titles.mine() : null, titlesOn ? titles.myChanges() : null]);
    return { mine: a.records, listed: b.records, titles: c?.titles ?? [], changes: d?.changes ?? [] };
  }, [titlesOn]);
  return (
    <Async state={state} empty={(d) => !d.mine.length && !d.listed.length && !d.titles.length && !d.changes.length} emptyState={
      <EmptyState k="right" title="Nothing registered yet" text="Register a dataset, some code, a result or an idea. You get a page that shows what you had and when." actions={[{ label: "Register something", onClick: onNew }]} />}>
      {(d) => {
        const asks = [...d.listed.filter((r) => r.my_answer_needed), ...d.titles.filter((t) => t.my_answer_needed)], open = d.changes.filter((c) => c.my_answer_needed);
        return (
          <div className="stack" style={{ gap: 28 }}>
            {(asks.length > 0 || open.length > 0) && <section className="stack" aria-label="Waiting for you"><h2>Waiting for you</h2>
              {open.map((c) => <ChangeCard key={c.id} c={c} meId={meId} onDone={state.reload} />)}
              <ul className={s.list}>{asks.map((x) => ("item_kind" in x ? <TitleRow key={x.id} t={x} /> : <RecordRow key={x.id} r={x} />))}</ul></section>}
            {(d.mine.length > 0 || d.titles.some((t) => !t.my_answer_needed)) && <section className="stack" aria-label="Yours"><h2>Yours</h2>
              <ul className={s.list}>{d.titles.filter((t) => !t.my_answer_needed).map((t) => <TitleRow key={t.id} t={t} />)}{d.mine.map((r) => <RecordRow key={r.id} r={r} />)}</ul></section>}
            {d.listed.some((r) => !r.my_answer_needed) && <section className="stack" aria-label="Others that list you"><h2>Others that list you</h2><ul className={s.list}>{d.listed.filter((r) => !r.my_answer_needed).map((r) => <RecordRow key={r.id} r={r} />)}</ul></section>}
          </div>);
      }}
    </Async>
  );
}

const PAGE = 20;
export function Browse({ titlesOn }: { titlesOn: boolean }) {
  const [what, setWhat] = useState<"records" | "titles">("records");
  const [kind, setKind] = useState("");
  const [typed, setTyped] = useState("");
  const [q, setQ] = useState("");
  const [more, setMore] = useState<{ records: IpRecord[]; titles: Title[]; end: boolean } | null>(null);
  const { busy, error, run } = useAct();
  const load = async (offset: number) => (what === "titles" ? { records: [], titles: (await titles.browse({ q, kind: kind || undefined, limit: PAGE, offset })).titles } : { records: (await ipregistry.browse({ q, kind: kind || undefined, limit: PAGE, offset })).records, titles: [] });
  const state = useApi(() => load(0), [what, kind, q]);
  const rows = { records: [...(state.data?.records ?? []), ...(more?.records ?? [])], titles: [...(state.data?.titles ?? []), ...(more?.titles ?? [])] };
  const n = rows.records.length + rows.titles.length, end = more ? more.end : n < PAGE;
  const reset = (f: () => void) => { f(); setMore(null); };
  const kinds = what === "titles" ? (["dataset", "model", "code", "analysis"] as const) : (["idea", "dataset", "code", "result"] as const);
  return (
    <div className="stack">
      <form className={s.two} role="search" onSubmit={(e: FormEvent) => { e.preventDefault(); reset(() => setQ(typed.trim())); }}>
        <div className="field"><label htmlFor="ip-q">Search</label><div className={s.actions} style={{ flexWrap: "nowrap" }}><input id="ip-q" type="search" maxLength={200} value={typed} onChange={(e) => setTyped(e.target.value)} style={{ flex: 1, minWidth: 0 }} /><button className="btn">Search</button></div></div>
        {titlesOn && <div className="field"><label htmlFor="ip-what">Show</label><Select id="ip-what" value={what} onChange={(v) => reset(() => { setWhat(v as "records"); setKind(""); })} options={[{ value: "records", label: "Records" }, { value: "titles", label: "Titles with shares" }]} /></div>}
        <div className="field"><label htmlFor="ip-k">Kind</label><Select id="ip-k" value={kind} onChange={(v) => reset(() => setKind(v))} options={[{ value: "", label: "Every kind" }, ...kinds.map((k) => ({ value: k, label: ITEM_LABEL[k] }))]} /></div>
      </form>
      <Async state={state} empty={() => !n} emptyState={<EmptyState k="search" title="Nothing found" text={q || kind ? "Try fewer words or another kind." : "No member has made anything public yet."} />}>
        {() => <ul className={s.list}>{rows.titles.map((t) => <TitleRow key={t.id} t={t} h="h2" />)}{rows.records.map((r) => <RecordRow key={r.id} r={r} h="h2" />)}</ul>}
      </Async>
      <ErrorLine text={error} />
      {!state.loading && n > 0 && !end && <div><button type="button" className="btn" disabled={busy} onClick={() => void run(async () => { const x = await load(n); setMore({ records: [...(more?.records ?? []), ...x.records], titles: [...(more?.titles ?? []), ...x.titles], end: x.records.length + x.titles.length < PAGE }); })}>Show more</button></div>}
    </div>
  );
}
