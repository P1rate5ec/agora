"use client";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { outsideear, type EarAdviser, type EarOffer, type PenName } from "@/lib/api/outsideear";
import { dayOf, errText } from "@/lib/outsideear/words";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { EmptyState, SwitchRow, toast } from "@/components/kit";

/** Everything for people who advise: their pen name and settings, and the questions waiting for them. */
export function Advise({ topics }: { topics: string[] }) {
  const state = useApi(async () => {
    const [adviser, pen, offers] = await Promise.all([outsideear.adviser(), outsideear.penName(), outsideear.offers()]);
    return { adviser, pen, offers };
  }, []);
  return (
    <Async state={state}>
      {(d) => (
        <>
          {d.adviser && <Offers items={d.offers} onChange={state.reload} />}
          <AdviserSetup key={JSON.stringify([d.adviser?.topics, d.pen?.pen_name])} topics={topics} adviser={d.adviser} pen={d.pen} onChange={state.reload} />
        </>
      )}
    </Async>
  );
}

export function Offers({ items, onChange }: { items: EarOffer[]; onChange: () => void }) {
  const router = useRouter();
  const [err, setErr] = useState<string | null>(null);
  async function answer(id: string, accept: boolean) {
    setErr(null);
    try {
      const r = await outsideear.respond(id, accept);
      if (r.conversation_id) return router.push(`/outside-ear/${encodeURIComponent(r.conversation_id)}`);
    } catch (x) {
      const m = errText(x);
      setErr(m === "This is no longer available." ? "This question is no longer open. Someone else may have taken it." : m);
    }
    onChange();
  }
  return (
    <section className="card stack" aria-label="Questions for you">
      <h2>Questions for you</h2>
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      {items.length === 0 ? <EmptyState compact glyph="ear" title="Nothing waiting" text="We tell you when someone's question fits your topics." /> : (
        <>
          <p className="small muted">Someone trusts strangers with this. Do not try to work out who they are, and do not share or repeat it. If you think you know them or anyone involved, pass.</p>
          <ul className="oe-items">
            {items.map((o) => (
              <li key={o.offer_id} className="oe-item">
                <strong>{o.topics}</strong>
                <p className="oe-text">{o.situation}</p>
                {o.answer_by && <p className="small muted">Open until {dayOf(o.answer_by)}. Others may be reading it too; the first to accept takes it.</p>}
                <div className="row">
                  <button type="button" className="btn btn-sm btn-primary" onClick={() => void answer(o.offer_id, true)}>I can help</button>
                  <ConfirmButton label="Pass" danger={false} yesLabel="Pass" question="Pass on this one? They are not told, and you will not see it again." onConfirm={() => answer(o.offer_id, false)} />
                </div>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

export function AdviserSetup({ topics, adviser, pen, onChange }: { topics: string[]; adviser: EarAdviser | null; pen: PenName | null; onChange: () => void }) {
  const [name, setName] = useState(pen?.pen_name ?? "");
  const [picked, setPicked] = useState<string[]>(adviser?.topics ?? []);
  const [cap, setCap] = useState(String(adviser?.monthly_capacity ?? 2));
  const [active, setActive] = useState(adviser?.active ?? true);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const all = [...topics, ...picked.filter((t) => !topics.includes(t))];
  async function save(e: FormEvent) {
    e.preventDefault();
    if (!picked.length) return setErr("Choose at least one topic.");
    setBusy(true);
    setErr(null);
    try {
      if (!pen || !pen.enabled || pen.pen_name !== name.trim()) await outsideear.savePenName(name.trim(), pen);
      await outsideear.saveAdviser({ topics: picked, monthly_capacity: Number(cap), active });
      toast({ message: "Saved.", tone: "success" });
      onChange();
    } catch (x) {
      setErr(errText(x));
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="card stack" onSubmit={save} aria-label="Being an adviser">
      <h2>{adviser ? "Your adviser settings" : "Become an adviser"}</h2>
      <p className="small">For faculty, staff scientists and senior people in industry. You answer junior researchers outside your own circle, as yourself but under a pen name. You are a peer, not a lawyer or counsellor, and you cannot promise to act for anyone.</p>
      {adviser && (
        <p className="notice" role="note">
          <strong>{adviser.verified ? "Seniority checked." : "Seniority not checked."}</strong> {adviser.basis}.{" "}
          {!adviser.verified && "Most people ask only checked advisers, so you may wait long. Ask Agora support to check your career stage, or sign in with ORCID and import your publications."}
        </p>
      )}
      <div className="field">
        <label htmlFor="oe-pen">Pen name</label>
        <input id="oe-pen" required minLength={3} maxLength={60} pattern="[A-Za-z0-9][A-Za-z0-9 _.\-]{2,59}" value={name} onChange={(e) => setName(e.target.value)} autoComplete="off" />
        <span className="hint">The person you advise sees this, never your real name. It is the same pen name everywhere on Agora.</span>
      </div>
      <fieldset className="field">
        <legend>Topics you can help with</legend>
        <div className="choice-grid">
          {all.map((t) => (
            <label key={t} className="check"><input type="checkbox" checked={picked.includes(t)}
              onChange={(e) => setPicked(e.target.checked ? [...picked, t] : picked.filter((x) => x !== t))} /> {t}</label>
          ))}
        </div>
      </fieldset>
      <div className="field">
        <label htmlFor="oe-cap">New conversations a month</label>
        <input id="oe-cap" type="number" min={1} max={20} required value={cap} onChange={(e) => setCap(e.target.value)} style={{ maxWidth: 120 }} />
        {adviser && <span className="hint">{adviser.used_this_month} started this month.</span>}
      </div>
      <SwitchRow label="Send me questions" hint="Off: questions waiting for you go to someone else. Open conversations stay open." checked={active} onChange={(e) => setActive(e.target.checked)} />
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      <div className="row">
        <button className="btn btn-primary" disabled={busy}>{busy ? "Saving…" : adviser ? "Save" : "Offer to advise"}</button>
        {adviser && <ConfirmButton label="Stop advising" yesLabel="Stop" question="Remove yourself as an adviser? Open conversations stay open until they end."
          onConfirm={async () => { try { await outsideear.leaveAdvising(); } catch (x) { setErr(errText(x)); } onChange(); }} />}
      </div>
    </form>
  );
}
