"use client";
import Link from "next/link";
import { useId, useState } from "react";
import { outsideTesters, type Programme, type Todo } from "@/lib/api/outsidetesters";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState } from "@/components/ui";
import { Select } from "@/components/kit";
import { ErrorLine, messageOf } from "@/components/trust/parts";
import css from "@/components/trust/trust.module.css";
import { bountyLine, DOMAIN, domainLabel, ENROLLMENT, statusLine, todoLines } from "./words";

function Item({ p, sub, todo }: { p: Programme; sub: string; todo?: Todo }) {
  const lines = todo ? todoLines(todo) : [];
  return (
    <li className={css.item}>
      <Link href={`/outside-testers/${encodeURIComponent(p.id)}`} className={css.link}>
        <span className={css.title}>{p.title}</span>
        <span className={css.sub}>{sub}</span>
        {lines.map((l) => <span key={l} className={`${css.turn} ${css.mine}`}>{l}</span>)}
      </Link>
    </li>
  );
}
function Section({ title, children, n }: { title: string; n: number; children: React.ReactNode }) {
  return n ? <section><h2>{title}</h2><ul className={css.list} aria-label={title}>{children}</ul></section> : null;
}

export function MyProgrammes({ onBrowse }: { onBrowse: () => void }) {
  const state = useApi(() => outsideTesters.mine(), []);
  return (
    <Async state={state} skeleton="row" skeletonCount={3} empty={(d) => !d.owned.length && !d.testing.length && !d.arbitrating.length} emptyState={
      <EmptyState k="outside" title="Nothing here yet" text="Test somebody else's system in your field, or let outside specialists test the system of your group."
        actions={[{ label: "Find a programme", onClick: onBrowse }, { label: "New programme", href: "/outside-testers/new" }]} />}>
      {(d) => (
        <div className={css.sections}>
          <Section title="I decide" n={d.arbitrating.length}>{d.arbitrating.map((p) => <Item key={p.id} p={p} todo={p.todo} sub={`${p.owner_group_name ?? "A group"} · ${statusLine(p)}`} />)}</Section>
          <Section title="My groups" n={d.owned.length}>{d.owned.map((p) => <Item key={p.id} p={p} todo={p.todo} sub={`${p.owner_group_name ?? "Your group"} · ${statusLine(p)}`} />)}</Section>
          <Section title="I test" n={d.testing.length}>{d.testing.map((p) => <Item key={p.id} p={p} todo={p.todo} sub={`${p.owner_group_name ?? "A group"} · ${p.status === "closed" ? "Closed" : ENROLLMENT[p.your_status] ?? p.your_status}`} />)}</Section>
        </div>)}
    </Async>
  );
}

export function OpenProgrammes() {
  const id = useId();
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  const [domain, setDomain] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const state = useApi(() => outsideTesters.browse({ q: q || undefined, domain: domain || undefined }), [q, domain]);
  async function more(before: string) {
    setBusy(true); setErr(null);
    try {
      const next = await outsideTesters.browse({ q: q || undefined, domain: domain || undefined, before });
      state.setData((cur) => ({ items: [...(cur?.items ?? []), ...next.items], next_before: next.next_before }));
    } catch (e) { setErr(messageOf(e)); } finally { setBusy(false); }
  }
  return (
    <>
      <form role="search" className="row" style={{ alignItems: "flex-end", marginBottom: 16 }} onSubmit={(e) => { e.preventDefault(); setQ(text.trim()); }}>
        <div className="field" style={{ flex: "1 1 200px", minWidth: 0 }}><label htmlFor={`${id}-q`}>Search</label>
          <input id={`${id}-q`} type="search" value={text} placeholder="Title, field or system" onChange={(e) => setText(e.target.value)} /></div>
        <div className="field" style={{ flex: "1 1 160px" }}><label htmlFor={`${id}-d`}>What is tested</label>
          <Select id={`${id}-d`} value={domain} onChange={setDomain} options={[{ value: "", label: "Everything" }, ...Object.entries(DOMAIN).map(([value, label]) => ({ value, label }))]} /></div>
        <button type="submit" className="btn">Search</button>
      </form>
      <Async state={state} skeleton="row" skeletonCount={3} empty={(d) => d.items.length === 0}
        emptyState={<EmptyState k="outside" title="No open programmes" text={q || domain ? "Nothing matches. Try another word or area." : "When a group opens its system to outside testers, it shows up here."} />}>
        {(d) => (
          <>
            <ul className={css.list} aria-label="Open programmes">
              {d.items.map((p) => <Item key={p.id} p={p} sub={[p.owner_group_name ?? "A group", p.field, domainLabel(p.domain), bountyLine(p)].join(" · ")} />)}
            </ul>
            <ErrorLine error={err} />
            {d.next_before && <p style={{ marginTop: 16 }}><button type="button" className="btn" disabled={busy} onClick={() => void more(d.next_before!)}>{busy ? "Loading…" : "Show more"}</button></p>}
          </>)}
      </Async>
    </>
  );
}
