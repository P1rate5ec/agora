"use client";
// Your deals: the ones waiting for you first, then the rest, by what they are to you.
import Link from "next/link";
import { useState } from "react";
import { escrow, type DealRow } from "@/lib/api/escrow";
import { formatDate } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { EmptyState, StatusTag } from "@/components/ui";
import { ErrorState, SegmentedControl, Skeleton } from "@/components/kit";
import { money, stateWord } from "./words";
import "@/styles/escrow.css";

const OVER = ["closed", "cancelled", "released", "refunded"];
const SIDE: Record<string, string> = { buyer: "You pay", seller: "You work for", arbiter: "You are the arbiter" };

export function DealList({ onNew }: { onNew: () => void }) {
  const q = useApi(() => escrow.list(), []);
  const [show, setShow] = useState("open");
  if (q.error) return <ErrorState message={q.error} onRetry={q.reload} />;
  if (q.loading || !q.data) return <Skeleton variant="row" count={4} label="Loading deals" />;
  if (!q.data.length) {
    return <EmptyState k="promise" title="No deals yet" text="A deal writes down who does what, by when and for how much. Both sides sign, the buyer pays, and the seller is paid when the work is accepted.">
      <button type="button" className="btn btn-primary" onClick={onNew}>Write a deal</button></EmptyState>;
  }
  const over = (d: DealRow) => OVER.includes(d.state);
  const rows = q.data.filter((d) => (show === "over" ? over(d) : !over(d)));
  const mine = rows.filter((d) => d.your_turn && !over(d)), rest = rows.filter((d) => !mine.includes(d));
  return (
    <div className="stack">
      <SegmentedControl label="Show" value={show} onChange={setShow} options={[{ value: "open", label: `Open (${q.data.filter((d) => !over(d)).length})` }, { value: "over", label: `Finished (${q.data.filter(over).length})` }]} />
      {!rows.length && <p className="muted">{show === "over" ? "Nothing finished yet." : "No open deal."}</p>}
      <Group title="Waiting for you" rows={mine} />
      <Group title={mine.length ? "Waiting for others" : show === "over" ? "Finished" : "Open deals"} rows={rest} />
    </div>
  );
}
function Group({ title, rows }: { title: string; rows: DealRow[] }) {
  if (!rows.length) return null;
  return (
    <section className="card esc-section" aria-label={title}>
      <h2 className="esc-h">{title}</h2>
      <ul className="esc-list">{rows.map((d) => (
        <li key={d.id}><Link className="esc-row" href={`/escrow/${encodeURIComponent(d.id)}`}>
          <span className="esc-row-title">{d.title}</span><span className="esc-amount">{money(d.total_minor, d.currency)}</span>
          <span className="small muted">{SIDE[d.your_role ?? ""] ?? ""}{d.your_role !== "arbiter" && d.with_name ? ` ${d.with_name}` : ""}{d.buyer_group_id && d.your_role === "buyer" ? ", for your group" : ""}{d.updated_at ? ` · ${formatDate(d.updated_at)}` : ""}</span>
          <span className="esc-row-side"><StatusTag status={d.state} label={stateWord(d.state)} /></span>
        </Link></li>))}</ul>
    </section>
  );
}
