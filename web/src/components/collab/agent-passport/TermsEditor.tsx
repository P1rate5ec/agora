"use client";
import { useRef, useState, type FormEvent } from "react";
import { groups, requests } from "@/lib/api";
import { ApiError } from "@/lib/api/http";
import { money, parseMoney, passport, type MyTerms, type Offer, type Terms, type TermsKind } from "@/lib/api/passport";
import { formatAbsolute } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { SectionHeading, Select, toast } from "@/components/kit";
import { errorText, Problem, useAction } from "./parts";

const MAX_OFFERS = 20;
const CURRENCIES = ["USD", "EUR", "GBP", "CAD"];
const HOURS: [number, string][] = [[24, "1 day"], [48, "2 days"], [72, "3 days"], [168, "1 week"], [336, "2 weeks"], [720, "30 days"]];
const hoursText = (h: number) => HOURS.find(([v]) => v === h)?.[1] ?? `${h} hours`;
const choices = (list: string[], now: string) => (list.includes(now) ? list : [...list, now]).map((c) => ({ value: c, label: c }));

interface Row { key: number; what: string; details: string; price: string; currency: string; hours: number; perWeek: string; limits: Record<string, unknown> }
const toRow = (o: Offer, key: number): Row => ({ key, what: o.request_type, details: o.description, price: o.price_minor ? (o.price_minor / 100).toFixed(2) : "",
  currency: o.currency, hours: o.response_hours, perWeek: o.limits.max_per_week === undefined ? "" : String(o.limits.max_per_week), limits: o.limits });
const blank = (key: number): Row => ({ key, what: "", details: "", price: "", currency: "USD", hours: 72, perWeek: "", limits: {} });

/** Form rows -> offers, or the first problem in words. */
export function toOffers(rows: Row[]): Offer[] | string {
  const out: Offer[] = [];
  for (const [i, r] of rows.entries()) {
    if (!r.what.trim()) return `Request ${i + 1}: write what they can ask for.`;
    const price = r.price.trim() ? parseMoney(r.price) : 0;
    if (price === null) return `Request ${i + 1}: write the price as an amount, like 20 or 20.50, or leave it empty for free.`;
    const week = r.perWeek.trim();
    if (week && !/^[1-9]\d{0,3}$/.test(week)) return `Request ${i + 1}: write how many per week as a whole number, or leave it empty.`;
    const { max_per_week: _old, ...limits } = r.limits;
    void _old;
    out.push({ request_type: r.what.trim(), description: r.details.trim(), price_minor: price, currency: r.currency, response_hours: r.hours,
      limits: week ? { ...limits, max_per_week: Number(week) } : limits });
  }
  return out;
}

const subjectKey = (t: { subject_kind: TermsKind; subject_id: string }) => `${t.subject_kind}:${t.subject_id}`;
const KIND: Record<TermsKind, string> = { user: "me", agent: "my agent", group: "my group" };

export function TermsTab() {
  const mine = useApi(() => passport.myTerms(), []);
  const [picked, setPicked] = useState("");
  return (
    <div className="stack">
      <section className="card stack" aria-labelledby="tm-mine">
        <SectionHeading id="tm-mine" glyph="write">What other people&rsquo;s agents may ask</SectionHeading>
        <p className="small muted">Publish a card so that other people&rsquo;s AI agents know what they may ask for, at what price and how fast you answer. It is not a contract and nothing is paid here.</p>
        <Async state={mine} skeleton="field">
          {(rows) => {
            const now = rows.find((t) => subjectKey(t) === picked) ?? rows[0];
            if (!now) return <EmptyState compact text="Nothing to publish for." />;
            return (
              <>
                <div className="field"><label htmlFor="tm-for">Card for</label>
                  <Select id="tm-for" value={subjectKey(now)} onChange={setPicked}
                    options={rows.map((t) => ({ value: subjectKey(t), label: `${t.name || "Me"} (${KIND[t.subject_kind]})${t.published ? " · published" : ""}` }))} />
                  <span className="hint">You can publish for yourself, your agents and groups you run.</span></div>
                <Editor key={`${subjectKey(now)}:${now.updated_at}:${now.published}`} terms={now} onSaved={mine.reload} />
              </>
            );
          }}
        </Async>
      </section>
      <ReadTerms />
    </div>
  );
}

function Editor({ terms, onSaved }: { terms: MyTerms; onSaved: () => void }) {
  const next = useRef(terms.offers.length + 1);
  const [rows, setRows] = useState<Row[]>(() => (terms.offers.length ? terms.offers.map(toRow) : [blank(0)]));
  const act = useAction();
  const set = (key: number, change: Partial<Row>) => setRows((rs) => rs.map((r) => (r.key === key ? { ...r, ...change } : r)));
  async function save(e: FormEvent) {
    e.preventDefault();
    const offers = toOffers(rows);
    if (typeof offers === "string") return act.setError(offers);
    if (await act.run(() => passport.publishTerms(terms.subject_kind, terms.subject_id, offers))) { toast("Published"); onSaved(); }
  }
  async function withdraw() {
    if (await act.run(() => passport.withdrawTerms(terms.subject_kind, terms.subject_id))) { toast("Card taken down"); onSaved(); }
  }
  return (
    <form className="stack" onSubmit={save} aria-label={`Card for ${terms.name || "me"}`} noValidate>
      <p className="small" role="status">{terms.published ? `Published${terms.updated_at ? `, last changed ${formatAbsolute(terms.updated_at)}` : ""}. Any member can read it, except people you blocked.`
        : terms.offers.length ? "Not published. Your last card is kept here." : "Not published yet."}</p>
      {rows.map((r, i) => {
        const id = (k: string) => `tm-${r.key}-${k}`;
        return (
          <fieldset key={r.key} className="stack"><legend>Request {i + 1}</legend>
            <div className="field"><label htmlFor={id("what")}>What they can ask for</label>
              <input id={id("what")} type="text" maxLength={64} value={r.what} placeholder="For example: a question about my dataset" onChange={(e) => set(r.key, { what: e.target.value })} /></div>
            <div className="field"><label htmlFor={id("details")}>Details (optional)</label>
              <textarea id={id("details")} rows={2} maxLength={500} value={r.details} onChange={(e) => set(r.key, { details: e.target.value })} /></div>
            <div className="row" style={{ alignItems: "flex-end" }}>
              <div className="field" style={{ flex: "1 1 110px" }}><label htmlFor={id("price")}>Price</label>
                <input id={id("price")} type="text" inputMode="decimal" autoComplete="off" value={r.price} placeholder="Free" onChange={(e) => set(r.key, { price: e.target.value })} /></div>
              <div className="field" style={{ flex: "1 1 110px" }}><label htmlFor={id("cur")}>Currency</label>
                <Select id={id("cur")} value={r.currency} onChange={(v) => set(r.key, { currency: v })} options={choices(CURRENCIES, r.currency)} /></div>
              <div className="field" style={{ flex: "1 1 130px" }}><label htmlFor={id("hours")}>Answer within</label>
                <Select id={id("hours")} value={String(r.hours)} onChange={(v) => set(r.key, { hours: Number(v) })}
                  options={[...HOURS, ...(HOURS.some(([h]) => h === r.hours) ? [] : [[r.hours, hoursText(r.hours)] as [number, string]])].map(([h, label]) => ({ value: String(h), label }))} /></div>
              <div className="field" style={{ flex: "1 1 130px" }}><label htmlFor={id("week")}>Most per week</label>
                <input id={id("week")} type="text" inputMode="numeric" autoComplete="off" value={r.perWeek} placeholder="No limit" onChange={(e) => set(r.key, { perWeek: e.target.value })} /></div>
            </div>
            {rows.length > 1 && <div><button type="button" className="btn btn-sm btn-ghost" aria-label={`Remove request ${i + 1}`} onClick={() => setRows(rows.filter((x) => x.key !== r.key))}>Remove</button></div>}
          </fieldset>
        );
      })}
      {rows.length < MAX_OFFERS && <div><button type="button" className="btn btn-sm" onClick={() => setRows([...rows, blank(next.current++)])}>Add another request</button></div>}
      <Problem text={act.error} />
      <div className="row">
        <button className="btn btn-primary" disabled={act.busy}>{act.busy ? "Saving…" : terms.published ? "Save changes" : "Publish"}</button>
        {terms.published && <ConfirmButton label="Take down" yesLabel="Take it down" className="" question="Nobody can read the card any more. It is kept here so you can publish it again." onConfirm={withdraw} />}
      </div>
    </form>
  );
}

/** Read a card: a connection's, or a group's I am in. */
function ReadTerms() {
  const who = useApi(() => Promise.all([requests.connections(), groups.mine()]).then(([people, gs]) => [
    ...people.map((p) => ({ value: `user:${p.user_id}`, label: p.display_name })), ...gs.map((g) => ({ value: `group:${g.id}`, label: `${g.name} (group)` }))]), []);
  const [value, setValue] = useState("");
  const [card, setCard] = useState<Terms | "none" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const last = useRef("");
  async function open(v: string) {
    last.current = v;
    setValue(v);
    setCard(null);
    setError(null);
    if (!v) return;
    const cut = v.indexOf(":");
    try {
      const t = await passport.terms(v.slice(0, cut) as TermsKind, v.slice(cut + 1));
      if (last.current === v) setCard(t);
    } catch (e) {
      if (last.current !== v) return;
      if (e instanceof ApiError && e.status === 404) setCard("none"); else setError(errorText(e));
    }
  }
  return (
    <section className="card stack" aria-labelledby="tm-read">
      <SectionHeading id="tm-read" glyph="read">Read someone&rsquo;s card</SectionHeading>
      <Async state={who} skeleton="field">
        {(options) => !options.length ? <p className="muted">Connect with someone or join a group to read their card.</p> : (
          <div className="field"><label htmlFor="tm-who">Person or group</label>
            <Select id="tm-who" value={value} onChange={(v) => void open(v)} options={[{ value: "", label: "Choose…" }, ...options]} /></div>
        )}
      </Async>
      <div aria-live="polite" className="stack">
        <Problem text={error} />
        {card === "none" && <p className="muted">No card is published there.</p>}
        {card && card !== "none" && (
          <>
            <ul className="stack">
              {card.offers.map((o, i) => (
                <li key={i} style={{ overflowWrap: "anywhere" }}><strong>{o.request_type}</strong>: {o.price_minor ? money(o.price_minor, o.currency) : "free"}, answer within {hoursText(o.response_hours)}
                  {typeof o.limits.max_per_week === "number" ? `, at most ${o.limits.max_per_week} per week` : ""}{o.description && <p className="small muted">{o.description}</p>}</li>
              ))}
            </ul>
            <p className="small muted">{card.notice}</p>
          </>
        )}
      </div>
    </section>
  );
}
