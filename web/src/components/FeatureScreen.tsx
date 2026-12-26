"use client";
import { ReportContent } from "@/components/ReportContent";
import { Select } from "@/components/kit/Select";
import { useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { probePath, type Feature, type Section } from "@/lib/features";
import { fillPath, isFeatureDisabled, toItems, tools, type Item } from "@/lib/api/tools";
import { groups } from "@/lib/api";
import { ApiError } from "@/lib/api/http";
import { ActionButton, DataView, fmt, itemVars, RequestForm } from "./FeatureParts";

export { actionVisible } from "./FeatureParts";
import { useApi } from "@/lib/useApi";
import { PageHeader, EmptyState, StatusTag } from "./ui";
import { Skeleton } from "./kit/Skeleton";
import { SecondOpinionButton } from "./SecondOpinion";

/** Nothing any more: the shell says "Mock data" once for the whole app (top bar and drawer), and a second tag on every
 * screen pushed the page down on phones. Kept so screens that place it need no change. */
export function PreviewTag() {
  return null;
}

export function Notices({ items }: { items?: string[] }) {
  if (!items?.length) return null;
  return (
    <div className="stack" style={{ marginBottom: 16 }}>
      {items.map((n) => <p key={n} className="notice" role="note">{n}</p>)}
    </div>
  );
}

export function GroupPicker({ value, onChange }: { value: string; onChange: (id: string) => void }) {
  const state = useApi(() => groups.mine(), []);
  const only = !value && state.data?.length === 1 ? String(state.data[0]!.id) : "";
  // One group: there is nothing to choose.
  useEffect(() => { if (only) onChange(only); }, [only]);  // eslint-disable-line react-hooks/exhaustive-deps -- runs once per answer
  if (state.error) return <p role="alert" className="alert alert-error">Could not load your groups: {state.error}</p>;
  const list = state.data ?? [];
  return (
    <div className="field" style={{ maxWidth: 360, marginBottom: 16 }}>
      <label htmlFor="group-picker">Group</label>
      <Select id="group-picker" value={value} onChange={(v) => onChange(v)} options={[{ value: "", label: state.loading ? "Loading…" : "Choose a group" }, ...list.map((g) => ({ value: String(g.id), label: g.name }))]} />
    </div>
  );
}

function pick(item: Item, keys: string[] | undefined): string {
  for (const k of keys ?? ["title", "name", "id"]) if (fmt(item[k])) return fmt(item[k]);
  return fmt(item.id) || "Untitled";
}

/** The value that fills `{id}` in a section's item actions. */
export function itemId(section: Pick<Section, "itemKey">, item: Item): string {
  const v = item[section.itemKey ?? "id"];
  return v === undefined || v === null ? "" : String(v);
}

/** The list a section shows, from the list response (`itemsKey`: one key of an object response). */
export function sectionItems(section: Pick<Section, "itemsKey">, data: unknown): Item[] {
  if (!section.itemsKey) return toItems(data);
  const v = data && typeof data === "object" ? (data as Record<string, unknown>)[section.itemsKey] : undefined;
  return Array.isArray(v) ? (v as Item[]) : v && typeof v === "object" ? [v as Item] : [];
}

export function CreateForm({ section, vars, onDone }: { section: Section; vars: Record<string, string | undefined>; onDone: () => void }) {
  const c = section.create!;
  return <RequestForm label={c.label} method={c.method ?? "POST"} path={c.path} fields={c.fields} vars={vars} onDone={onDone} saved={!!section.list} show={c.show} />;
}

export function SectionView({ section, vars }: { section: Section; vars: Record<string, string | undefined> }) {
  return <ListSection section={section} vars={vars} />;
}

/** A section with no list route: the member enters the item's id and its detail sections open. */
function LookupSection({ section, vars, nested }: { section: Section; vars: Record<string, string | undefined>; nested: boolean }) {
  const [draft, setDraft] = useState("");
  const [id, setId] = useState("");
  const Heading = nested ? "h3" : "h2";
  const inputId = `lookup-${section.title.replace(/\W+/g, "-")}`;
  return (
    <section className={nested ? "feature-sub" : "card"} aria-label={section.title} style={nested ? SUB_STYLE : undefined}>
      <Heading>{section.title}</Heading>
      {section.hint && <p className="small muted" style={{ margin: "4px 0 0" }}>{section.hint}</p>}
      <form className="inline-ask" style={{ margin: "12px 0" }} aria-label={section.title} onSubmit={(e) => { e.preventDefault(); setId(draft.trim()); }}>
        <label htmlFor={inputId} className="small">{section.lookup!.label}</label>
        <input id={inputId} value={draft} onChange={(e) => setDraft(e.target.value)} autoComplete="off" required />
        <button type="submit" className="btn btn-sm btn-primary">Open</button>
        {id && <button type="button" className="btn btn-sm btn-ghost" onClick={() => { setId(""); setDraft(""); }}>Close</button>}
      </form>
      {section.lookup!.hint && !id && <p className="small muted">{section.lookup!.hint}</p>}
      {id && (
        <div className="stack" role="group" aria-label={`${section.title}: details`}>
          {(section.detail ?? []).map((d) => <ListSection key={`${id}:${d.title}`} section={d} nested vars={{ ...vars, ppid: vars.pid, pid: id }} />)}
        </div>
      )}
    </section>
  );
}

const SUB_STYLE = { borderLeft: "2px solid var(--line-2, var(--border))", paddingLeft: 12 } as const;

function ListSection({ section, vars, nested = false }: { section: Section; vars: Record<string, string | undefined>; nested?: boolean }) {
  let path: string | null = null;
  try {
    path = section.list ? fillPath(section.list, vars) : null;
  } catch {
    path = null;
  }
  // A single record that does not exist yet (404, e.g. "no profile") is shown as empty, not as an error.
  const state = useApi(() => (path ? (section.single ? tools.get(path).catch((e) => {
    if (e instanceof ApiError && e.status === 404 && e.message !== "feature not enabled") return {};
    throw e;
  }) : section.itemsKey ? tools.get(path).then((d) => sectionItems(section, d)) : tools.list(path)) : Promise.resolve(null)), [path]);
  const [open, setOpen] = useState(false);
  const [opened, setOpened] = useState<string | null>(null);
  if (section.lookup) return <LookupSection section={section} vars={vars} nested={nested} />;
  const notReady = section.list && !path;
  const Heading = nested ? "h3" : "h2";
  return (
    <section className={nested ? "feature-sub" : "card"} aria-label={section.title} style={nested ? SUB_STYLE : undefined}>
      <div className="spread">
        <Heading>{section.title}</Heading>
        {section.create && section.list && (
          <button type="button" className="btn btn-sm" aria-expanded={open} onClick={() => setOpen((o) => !o)}>{open ? "Cancel" : section.create.label}</button>
        )}
      </div>
      {section.hint && <p className="small muted" style={{ margin: "4px 0 0" }}>{section.hint}</p>}
      {section.create && (open || !section.list) && !notReady && (
        <div style={{ margin: "12px 0" }}><CreateForm section={section} vars={vars} onDone={() => { setOpen(false); state.reload(); }} /></div>
      )}
      {notReady ? <p className="muted">Choose a group first.</p>
        : !section.list ? null
        : state.error === "feature not enabled" ? <p className="muted" role="status">This is not available yet.</p>
        : state.error ? <p role="alert" className="alert alert-error">{state.error} <button type="button" className="btn btn-sm btn-ghost" onClick={state.reload}>Try again</button></p>
                // null: the placeholder from before a group was picked, while the real list loads (useApi keeps old data).
        : state.loading || state.data == null ? <Skeleton variant="row" count={3} />
        : section.single ? <DataView data={state.data} />
        : (state.data as Item[]).length === 0 ? <EmptyState />
        : (
          <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }}>
            {(state.data as Item[]).map((item, i) => {
              const id = itemId(section, item);
              const isOpen = !!section.detail && opened === (id || String(i));
              return (
                <li key={id || i} style={{ borderTop: i ? "1px solid var(--border)" : undefined, paddingTop: i ? 12 : 0 }}>
                  <div className="spread">
                    <div>
                      <strong>{pick(item, section.titleKeys)}</strong>
                      <div className="row small muted">
                        {(section.metaKeys ?? []).map((k) => fmt(item[k]) && (k === "status" || k === "state"
                          ? <StatusTag key={k} status={fmt(item[k])} label={`${k}: ${fmt(item[k])}`} />
                          : <span key={k} className="tag">{k.replace(/_/g, " ")}: {fmt(item[k])}</span>))}
                        {(item.label === "AI" || item.is_ai === true) && <span className="tag tag-ai">AI</span>}
                      </div>
                    </div>
                    {(section.actions || section.detail || section.report) && (
                      <div className="row">
                        {section.detail && id && (
                          <button type="button" className="btn btn-sm" aria-expanded={isOpen} onClick={() => setOpened(isOpen ? null : id)}>{isOpen ? "Close" : "Open"}</button>
                        )}
                        {(section.actions ?? []).map((a) => <ActionButton key={a.label} a={a} id={id} item={item} vars={vars} onDone={state.reload} />)}
                        {section.report && <ReportContent surface={section.report} id={id} what={pick(item, section.titleKeys)} />}
                      </div>
                    )}
                  </div>
                  {isOpen && (
                    <div className="stack" style={{ marginTop: 12 }} role="group" aria-label={`${pick(item, section.titleKeys)}: details`}>
                      {section.detail!.map((d) => <ListSection key={d.title} section={d} nested vars={{ ...vars, ...itemVars(item), ppid: vars.pid, pid: id }} />)}
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
    </section>
  );
}

/** Registry sections for one opened item, for hand-built item pages (the escrow deal page): `{pid}` is the item. */
export function ItemSections({ sections, id, label }: { sections: Section[]; id: string; label: string }) {
  return (
    <div className="stack" role="group" aria-label={label}>
      {sections.map((s) => <ListSection key={s.title} section={s} vars={{ pid: id }} />)}
    </div>
  );
}

export function FeatureScreen({ feature }: { feature: Feature }) {
  const [groupId, setGroupId] = useState(useSearchParams()?.get("group") ?? "");  // a notification names its group
  const flagProbe = useApi(
    () => {
      const probe = feature.flagged ? probePath(feature) : undefined;
      return probe ? tools.get(probe).then(() => true, (e) => !isFeatureDisabled(e)) : Promise.resolve(true);
    },
    [feature.slug],
  );
  const vars = { group_id: groupId || undefined };
  return (
    <>
      <PageHeader title={feature.label} subtitle={feature.description} actions={<div className="row"><PreviewTag />{feature.secondOpinion && <SecondOpinionButton contextKind={feature.secondOpinion} groupId={groupId || undefined} />}</div>} />
      <Notices items={feature.notices} />
      {flagProbe.data === false ? (
        <div className="card"><p className="muted">This is not available yet.</p></div>
      ) : (
        <>
          {feature.needsGroup && <GroupPicker value={groupId} onChange={setGroupId} />}
          {feature.sections.map((s) => <SectionView key={s.title} section={s} vars={vars} />)}
        </>
      )}
    </>
  );
}
