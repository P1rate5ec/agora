"use client";
// The agreed terms, what changed since the last version, and signing exactly what is on the screen.
import { useState } from "react";
import { escrow, type Deal, type TermChange } from "@/lib/api/escrow";
import { useApi } from "@/lib/useApi";
import { formatAbsolute } from "@/lib/format";
import { BottomSheet } from "@/components/kit";
import { feeHow } from "./Fees";
import { OwnershipFact } from "./Ownership";
import { Ask, Fact, Section, type Part } from "./parts";
import { TermsFields } from "./TermsFields";
import { fromDeal, problemsOf, toApi } from "./termsDraft";
import { buyerId, cap, changeWords, feeOf, money, nameOf, percent, PRE_FUNDING, roleWord, valueWords } from "./words";

export function Terms({ deal, act }: Part) {
  const c = deal.card ?? {};
  const pre = PRE_FUNDING.includes(deal.state);
  const party = deal.your_role === "buyer" || deal.your_role === "seller";
  const fee = (deal.milestones ?? []).reduce((s, m) => s + feeOf(m.amount_minor, deal.fee_bps ?? 0), 0);
  const signed = (yes?: boolean) => (pre ? (yes ? " (signed)" : deal.state === "draft" ? "" : " (not signed yet)") : "");
  return (
    <Section title="Terms" glyph="promise">
      {pre && deal.last_change && <Changes deal={deal} />}
      <dl className="esc-facts">
        <Fact k="Buyer">{nameOf(deal, buyerId(deal))}{deal.your_role === "buyer" ? ", your side" : ""}{signed(deal.buyer_signed)}</Fact>
        <Fact k="Seller">{nameOf(deal, deal.seller_id)}{deal.your_role === "seller" ? ", you" : ""}{signed(deal.seller_signed)}</Fact>
        <Fact k="What is delivered">{c.deliverable || deal.description || "Not described"}</Fact>
        {c.deliverable && deal.description && <Fact k="More">{deal.description}</Fact>}
        <Fact k="Price">{money(deal.total_minor, deal.currency)}</Fact>
        <Fact k="Agora's fee">{percent(deal.fee_bps ?? 0)} on what the seller is paid, at most {money(fee, deal.currency)}. {feeHow(deal)}</Fact>
        <Fact k="Payment">{deal.buyer_group_id ? "From the group's wallet, after a group vote" : deal.rail === "crypto" ? `Bitcoin (${deal.network ?? "test network"}): two of three keys sign every payment` : "Card: payment on acceptance"}</Fact>
        <Fact k="Deliver by">{c.delivery_deadline ? <>{formatAbsolute(c.delivery_deadline)}{c.grace_hours ? `, plus ${c.grace_hours} hours` : ""}. After that, what is missing goes back to the buyer.</> : "No date agreed"}</Fact>
        <Fact k="Review time">{c.review_window_hours ? `${c.review_window_hours} hours after each delivery. If the buyer says nothing, the seller is paid.` : "As set by Agora"}</Fact>
        <Fact k="Licence">{c.licence?.terms || "Nothing agreed about who may use the result"}</Fact>
        <OwnershipFact deal={deal} />
        {!!c.expertise?.length && <Fact k="Arbiter needs">{c.expertise.join(", ")}</Fact>}
      </dl>
      {deal.initiated_by_agent && <p className="small muted flush">Drafted by the AI agent {nameOf(deal, deal.initiated_by_agent)}. Only people can sign.</p>}
      {pre && party && (
        <div className="esc-actions">
          {deal.state === "proposed" && !(deal.your_role === "buyer" ? deal.buyer_signed : deal.seller_signed) && <Sign deal={deal} act={act} />}
          {!deal.keys_fixed && <Change deal={deal} act={act} />}
        </div>
      )}
      {pre && party && deal.keys_fixed && <p className="small muted flush">The deposit address was already given out, so the terms are fixed. To change something, cancel this deal and make a new one.</p>}
    </Section>
  );
}

function Changes({ deal }: { deal: Deal }) {
  const x = deal.last_change!;
  return (
    <div role="group" aria-label="Last change" className="stack">
      <p className="small flush"><strong>{cap(roleWord(x.by_role, deal.your_role))} changed the terms</strong> on {formatAbsolute(x.at)}. Both have to sign the new version.</p>
      <ul className="esc-diff">{x.changes.map((c) => <Diff key={c.field} c={c} currency={deal.currency} />)}</ul>
    </div>
  );
}
function Diff({ c, currency }: { c: TermChange; currency: string }) {
  return (
    <li><strong className="small">{changeWords(c.field)}</strong><br />
      <span className="sr-only">before: </span><del>{valueWords(c.field, c.before, currency)}</del><span aria-hidden="true"> → </span>
      <span className="sr-only">now: </span><ins>{valueWords(c.field, c.after, currency)}</ins></li>
  );
}

function Sign({ deal, act }: Part) {
  const [read, setRead] = useState(false);
  const buyer = deal.your_role === "buyer";
  return (
    <Ask primary label="Sign the terms" title="Sign these terms?" yes="Sign" ready={read} onOpen={() => setRead(false)}
      onYes={() => act(() => escrow.sign(deal.id, deal.terms_digest), "Signed")}>
      <p className="flush">{buyer ? <>{deal.buyer_group_id ? "Your group" : "You"} will pay <strong>{money(deal.total_minor, deal.currency)}</strong> for <strong>{deal.title}</strong>, delivered by {nameOf(deal, deal.seller_id)}.</>
        : <>You will deliver <strong>{deal.title}</strong> to {nameOf(deal, buyerId(deal))} for <strong>{money(deal.total_minor, deal.currency)}</strong>.</>}</p>
      {!!deal.card?.licence?.transfer_share_bps && <p className="flush"><strong>Ownership:</strong> {percent(deal.card.licence.transfer_share_bps)} of the registered work named in the terms passes {buyer ? "to you" : `from you to ${nameOf(deal, buyerId(deal))}`} after the last payment.</p>}
      <p className="small muted flush">Your signature counts for the version on this page. If anything is changed later, it falls away and you are asked again. {buyer ? "Nothing is charged by signing." : ""}</p>
      <label className="check"><input type="checkbox" checked={read} onChange={(e) => setRead(e.target.checked)} /> I have read every term on this page</label>
    </Ask>
  );
}

function Change({ deal, act }: Part) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" className="btn btn-sm" onClick={() => setOpen(true)}>{deal.state === "draft" ? "Edit the terms" : "Suggest a change"}</button>
      <BottomSheet open={open} onClose={() => setOpen(false)} title={deal.state === "draft" ? "Edit the terms" : "Suggest a change"} size="full" width={720}
        description={deal.state === "draft" ? undefined : "Both signatures fall away and the other side sees exactly what you changed."}>
        {open && <ChangeForm deal={deal} act={act} close={() => setOpen(false)} />}
      </BottomSheet>
    </>
  );
}
function ChangeForm({ deal, act, close }: Part & { close: () => void }) {
  const options = useApi(() => escrow.options().catch(() => undefined), []);
  const [t, set] = useState(() => fromDeal(deal));
  const [errs, setErrs] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  return (
    <form className="stack esc-sheet" aria-label="Change the terms" noValidate onSubmit={async (e) => {
      e.preventDefault();
      const wrong = problemsOf(t, options.data?.max_deal_minor);
      setErrs(wrong);
      if (wrong.length || busy) return;
      setBusy(true);
      const { currency, ...rest } = toApi(t, deal);
      try {
        await escrow.changeTerms(deal.id, { ...rest, ...(deal.rail === "crypto" ? {} : { currency }) });
      } catch (x) {
        setErrs([x instanceof Error ? x.message : "The change could not be saved. Try again."]);
        return;
      } finally {
        setBusy(false);
      }
      close();
      void act(async () => undefined, "Terms saved");
    }}>
      <TermsFields t={t} set={set} options={options.data} bitcoin={deal.rail === "crypto"} group={!!deal.buyer_group_id} seller={deal.your_role === "seller"} sellerId={deal.seller_id} />
      {errs.length > 0 && <div role="alert" className="alert alert-error"><ul className="flush">{errs.map((x) => <li key={x}>{x}</li>)}</ul></div>}
      <div className="esc-actions"><button className="btn btn-primary" disabled={busy}>{busy ? "Saving…" : "Save the terms"}</button>
        <button type="button" className="btn btn-ghost" onClick={close}>Cancel</button></div>
    </form>
  );
}
