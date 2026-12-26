"use client";
// "My offers and needs": add, edit, pause, remove.
import { useState } from "react";
import { Async, StatusTag } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { EmptyState, toast } from "@/components/kit";
import type { ApiState } from "@/lib/useApi";
import { categoryLabel, favorApi, type Item } from "./api";
import { ItemForm } from "./ItemForm";
import { errorText, hoursText, itemState } from "./words";
import s from "./favor.module.css";

function Row({ item, onSaved, onEdit, onShowLoops }: { item: Item; onSaved: (i: Item) => void; onEdit: () => void; onShowLoops: () => void }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const run = async (act: () => Promise<Item>, done: string) => {
    setBusy(true);
    setError("");
    try {
      onSaved(await act());
      toast(done);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };
  const state = itemState(item);
  const fixed = item.status === "reserved" || item.status === "used";
  const button = (label: string, act: () => Promise<Item>, done: string, primary = false) => (
    <button type="button" className={`btn btn-sm${primary ? " btn-primary" : ""}`} disabled={busy} aria-label={`${label}: ${item.title}`}
      onClick={() => void run(act, done)}>{label}</button>
  );
  return (
    <li className="card stack">
      <div className={`row ${s.head}`}>
        <h3 className={`${s.title} flush`}>{item.title}</h3>
        <StatusTag status={item.status} label={state.label} />
      </div>
      <p className="small muted flush">{categoryLabel(item.category)} · {hoursText(item.hours)} · {item.remote_ok ? "remote is fine" : `in person, ${item.region}`}</p>
      {state.hint && <p className="small flush">{state.hint}</p>}
      {error && <p className="alert alert-error" role="alert">{error}</p>}
      <div className="row">
        {item.status === "draft" && button("Approve", () => favorApi.approve(item.id), "Approved.", true)}
        {(item.status === "paused" || item.lapsed) && item.status !== "draft" && button(item.lapsed ? "List again" : "Resume", () => favorApi.resume(item.id), "Listed again.")}
        {item.status === "open" && !item.lapsed && button("Pause", () => favorApi.pause(item.id), "Paused.")}
        {item.status === "reserved" && <button type="button" className="btn btn-sm" onClick={onShowLoops}>Go to the loop</button>}
        {!fixed && <button type="button" className="btn btn-sm" aria-label={`Edit: ${item.title}`} onClick={onEdit}>Edit</button>}
        {!fixed && <ConfirmButton label="Remove" question={`Remove “${item.title}”?`} yesLabel="Yes, remove"
          onConfirm={() => run(() => favorApi.remove(item.id), "Removed.")} />}
      </div>
    </li>
  );
}

export function Listings({ state, more, onMore, onShowLoops }: {
  state: ApiState<Item[]>; more: boolean; onMore: () => void; onShowLoops: () => void;
}) {
  const [form, setForm] = useState<{ item?: Item } | null>(null);
  const saved = (i: Item) => state.setData((all) => {
    const rest = all ?? [];
    return rest.some((x) => x.id === i.id) ? rest.map((x) => (x.id === i.id ? i : x)) : [i, ...rest];
  });
  return (
    <div className="stack">
      {form
        ? <ItemForm key={form.item?.id ?? "new"} item={form.item} onCancel={() => setForm(null)} onDone={(i) => {
            saved(i);
            setForm(null);
            toast(i.status === "review" ? "Saved. Staff will check it before it is used." : "Saved.");
          }} />
        : <div className="row"><button type="button" className="btn btn-primary" onClick={() => setForm({})}>Add an offer or need</button></div>}
      <Async state={state}>
        {(all) => {
          const shown = all.filter((i) => i.status !== "withdrawn");
          if (!shown.length) return <EmptyState glyph="quiet" title="Nothing listed yet" text="Add one thing you can offer and one thing you need. Loops need both." />;
          return (
            <>
              {(["offer", "need"] as const).map((kind) => {
                const rows = shown.filter((i) => i.kind === kind);
                const heading = kind === "offer" ? "I can offer" : "I need";
                return (
                  <section key={kind} aria-label={heading} className="stack">
                    <h2>{heading}</h2>
                    {!rows.length && <p className="muted small flush">{kind === "offer" ? "No offer yet. A loop needs something you can give." : "No need yet. A loop needs something you can receive."}</p>}
                    <ul className={`${s.plain} stack`}>
                      {rows.map((i) => <Row key={i.id} item={i} onSaved={saved} onEdit={() => setForm({ item: i })} onShowLoops={onShowLoops} />)}
                    </ul>
                  </section>
                );
              })}
              {more && <button type="button" className="btn" onClick={onMore}>Show more listings</button>}
            </>
          );
        }}
      </Async>
    </div>
  );
}
