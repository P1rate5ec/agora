"use client";
import { useId, useState } from "react";
import { payments, type Entry, type EntryKind, type StatementFilter } from "@/lib/api/payments";
import { moneyText, signedMoney } from "@/lib/money";
import { formatAbsolute, formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { EmptyState, SegmentedControl, Select } from "@/components/kit";
import { Problem, useAction } from "./bits";
import s from "./payments.module.css";

const KINDS: Record<EntryKind, string> = { credit: "Money added", charge: "Paid for something", transfer: "Moved between wallets", refund: "Refund to the payer", chargeback: "Taken back by a bank" };

function saveText(name: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

/** Every movement of one wallet, newest first, with the balance after each. Days are UTC, as the CSV says. */
export function Statement({ walletId, currency }: { walletId: string; currency: string }) {
  const id = useId();
  const [f, setF] = useState<StatementFilter>({});
  const { busy, err, run, setErr } = useAction();
  const filtered = Object.values(f).some(Boolean);
  const badDays = !!f.since && !!f.until && f.since > f.until;
  const set = (x: StatementFilter) => { setErr(null); setF((cur) => ({ ...cur, ...x })); };
  return (
    <section className="stack" aria-label="Statement">
      <SegmentedControl label="Direction" size="sm" value={f.direction ?? "all"} onChange={(v) => set({ direction: v === "all" ? undefined : (v as "in" | "out") })}
        options={[{ value: "all", label: "All" }, { value: "in", label: "In" }, { value: "out", label: "Out" }]} />
      <div className={s.filters}>
        <div className="field"><label htmlFor={`${id}-k`}>Type</label>
          <Select id={`${id}-k`} value={f.kind ?? ""} onChange={(v) => set({ kind: (v || undefined) as EntryKind | undefined })}
            options={[{ value: "", label: "Every type" }, ...Object.entries(KINDS).map(([value, label]) => ({ value, label }))]} /></div>
        <div className="field"><label htmlFor={`${id}-a`}>From</label><input id={`${id}-a`} type="date" value={f.since ?? ""} max={f.until} onChange={(e) => set({ since: e.target.value || undefined })} /></div>
        <div className="field"><label htmlFor={`${id}-b`}>To</label><input id={`${id}-b`} type="date" value={f.until ?? ""} min={f.since} onChange={(e) => set({ until: e.target.value || undefined })} /></div>
      </div>
      {(f.since || f.until) && <p className="small muted" style={{ margin: 0 }}>Days are counted in UTC, the same as in the CSV file.</p>}
      {badDays ? <p className="alert alert-error" role="alert">The first day is after the last day.</p>
        : <Pages key={JSON.stringify([walletId, f])} walletId={walletId} f={f} filtered={filtered} onClear={() => setF({})} />}
      <Problem text={err} />
      <div className={s.acts}>
        <button type="button" className="btn btn-sm" disabled={busy || badDays}
          onClick={() => run(async () => saveText(`agora-wallet-${currency.toLowerCase()}.csv`, await payments.statementCsv(walletId, f)))}>
          {busy ? "Preparing…" : filtered ? "Download these as CSV" : "Download CSV"}
        </button>
        {filtered && <button type="button" className="btn btn-sm btn-ghost" onClick={() => setF({})}>Clear filters</button>}
      </div>
    </section>
  );
}

function Pages({ walletId, f, filtered, onClear }: { walletId: string; f: StatementFilter; filtered: boolean; onClear: () => void }) {
  const first = useApi(() => payments.statement(walletId, f), [walletId]);
  const [more, setMore] = useState<{ rows: Entry[]; next: string | null } | null>(null);
  const { busy, err, run } = useAction();
  return (
    <Async state={first} skeleton="row" skeletonCount={3} empty={(d) => d.count === 0}
      emptyState={filtered ? <EmptyState compact glyph="ledger" title="Nothing matches" text="No movement fits these filters." actions={[{ label: "Clear filters", onClick: onClear }]} />
        : <EmptyState compact glyph="ledger" title="No movements yet" text="Every top-up, payment and refund will be listed here." />}>
      {(d) => {
        const rows = [...d.entries, ...(more?.rows ?? [])];
        const next = more ? more.next : d.next_cursor;
        return (
          <div className="stack">
            <p className={s.sum} role="status">{d.count} {d.count === 1 ? "movement" : "movements"} · in <span className={s.num}>{moneyText(d.in_minor, d.wallet.currency)}</span> · out <span className={s.num}>{moneyText(d.out_minor, d.wallet.currency)}</span></p>
            <ul className={s.rows} aria-label="Movements, newest first">
              {rows.map((x) => (
                <li key={x.entry_id} className={s.row}>
                  <div className={s.what}><p>{x.memo || KINDS[x.kind]}</p><p className={s.meta}>{x.memo ? `${KINDS[x.kind]} · ` : ""}<time dateTime={x.created_at} title={formatAbsolute(x.created_at)}>{formatDay(x.created_at)}</time></p></div>
                  <div className={s.money}><p className={`${s.num}${x.amount_minor > 0 ? ` ${s.in}` : ""}`}>{signedMoney(x.amount_minor, x.currency)}</p><p className={`${s.meta} ${s.num}`}>Balance {moneyText(x.balance_after_minor, x.currency)}</p></div>
                </li>
              ))}
            </ul>
            <Problem text={err} />
            {next && <div><button type="button" className="btn btn-sm" disabled={busy} onClick={() => run(async () => {
              const p = await payments.statement(walletId, f, next);
              setMore((cur) => ({ rows: [...(cur?.rows ?? []), ...p.entries], next: p.next_cursor }));
            })}>{busy ? "Loading…" : `Show more (${d.count - rows.length} left)`}</button></div>}
          </div>
        );
      }}
    </Async>
  );
}
