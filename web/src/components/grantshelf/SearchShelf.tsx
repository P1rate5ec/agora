"use client";
import { useState, type FormEvent } from "react";
import { grantshelf, type GrantCard, type Part, type SearchQuery } from "@/lib/api/grantshelf";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState } from "@/components/ui";
import { Select } from "@/components/kit";
import { GrantLine, grantName, message, PART_LABELS, PenName } from "./shared";
import { ReportContent } from "@/components/ReportContent";

export function SearchShelf({ hasKey, onAsked }: { hasKey: boolean; onAsked: () => void }) {
  const [q, setQ] = useState<SearchQuery>({});
  const res = useApi(() => grantshelf.search(q), [JSON.stringify(q)]);
  const [asking, setAsking] = useState<string | null>(null);
  const filtered = Object.values(q).some(Boolean);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    const s = (k: string) => String(fd.get(k) ?? "").trim() || undefined;
    setAsking(null);
    setQ({ funder: s("funder"), scheme: s("scheme"), field: s("field"), year: Number(s("year")) || undefined });
  }
  return (
    <div className="stack">
      <form className="card stack" onSubmit={submit} role="search" aria-label="Search the shelf">
        <div className="grant-fields">
          <div className="field"><label htmlFor="gs-funder">Funder</label><input id="gs-funder" name="funder" type="text" maxLength={200} /></div>
          <div className="field"><label htmlFor="gs-scheme">Scheme</label><input id="gs-scheme" name="scheme" type="text" maxLength={200} /></div>
          <div className="field"><label htmlFor="gs-field">Field</label><input id="gs-field" name="field" type="text" maxLength={200} /></div>
          <div className="field"><label htmlFor="gs-year">Year</label><input id="gs-year" name="year" type="number" min={1990} max={2100} /></div>
        </div>
        <div><button className="btn btn-primary">Search</button></div>
      </form>
      <section className="card stack" aria-labelledby="gs-res">
        <h2 id="gs-res">On the shelf</h2>
        <p className="small muted">You see what each application was for and how it ended. The lender decides about every request.</p>
        <Async state={res} skeleton="row" skeletonCount={3} empty={(d) => d.length === 0}
          emptyState={filtered ? <EmptyState k="shelf" title="Nothing matches" text="Try only the funder, or a wider field." />
            : <EmptyState k="shelf" title="The shelf is empty" text="Nobody is lending an application you can borrow yet. You could be the first to lend one." />}>
          {(rows) => (
            <ul className="vault-rows">
              {rows.map((g) => (
                <li key={g.id} className="stack">
                  <div className="spread">
                    <GrantLine g={g} />
                    <button type="button" className="btn btn-sm" aria-expanded={asking === g.id} aria-label={`Ask to borrow: ${grantName(g)}`}
                      onClick={() => setAsking(asking === g.id ? null : g.id)}>Ask to borrow</button>
                  </div>
                  <p className="small muted">Offers: {g.offers.map((p) => PART_LABELS[p]).join(", ")}. Lent by <PenName who={g.lender} fallback="a member who stays anonymous" />.</p>
                  <div><ReportContent surface="grantshelf:application" id={g.id} what="this listing" /></div>
                  {asking === g.id && <AskForm g={g} hasKey={hasKey} onAsked={onAsked} />}
                </li>
              ))}
            </ul>
          )}
        </Async>
      </section>
    </div>
  );
}

function AskForm({ g, hasKey, onAsked }: { g: GrantCard; hasKey: boolean; onAsked: () => void }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function ask(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    setBusy(true);
    setErr(null);
    try {
      await grantshelf.request(g.id, String(fd.get("part")) as Part, String(fd.get("message") ?? ""));
      onAsked();
    } catch (x) {
      setErr(message(x));
      setBusy(false);
    }
  }
  if (!hasKey) return <p role="note" className="alert alert-warning">You need a vault key first, because the lender locks the copy to it. Set it up at the top of this page; it takes a minute.</p>;
  return (
    <form className="vault-panel stack" onSubmit={ask} aria-label={`Ask to borrow ${grantName(g)}`}>
      <div className="field">
        <label htmlFor={`gp-${g.id}`}>Which part</label>
        <Select id={`gp-${g.id}`} name="part" options={g.offers.map((p) => ({ value: p, label: PART_LABELS[p] }))} />
      </div>
      <div className="field">
        <label htmlFor={`gm-${g.id}`}>Message (optional)</label>
        <textarea id={`gm-${g.id}`} name="message" rows={3} maxLength={1000} aria-describedby={`gmh-${g.id}`} />
        <span id={`gmh-${g.id}`} className="hint">For example, which call you are applying to. Leave your name out if you want to stay unknown.</span>
      </div>
      <p className="small muted">The lender sees your pen name if you have one, the fields and career stage your profile shows them, and this message. Not your name or
        profile. A lender who is also your connection could recognise you by your vault key.</p>
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      <div><button className="btn btn-sm btn-primary" disabled={busy}>{busy ? "Sending…" : "Send request"}</button></div>
    </form>
  );
}
