"use client";
import { useState } from "react";
import { payments, type PayConfig, type PayMethod, type Share } from "@/lib/api/payments";
import { moneyText } from "@/lib/money";
import { useApi } from "@/lib/useApi";
import { Async, StatusTag } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { BottomSheet, EmptyState, toast } from "@/components/kit";
import { canPay, monthText, Problem, useAction, useOpenCheckout, type People } from "./bits";
import { firstMethod, MethodChoice } from "./TopUpSheet";
import s from "./payments.module.css";

const LABEL = { open: "To pay", paid: "Paid", waived: "Waived", cancelled: "Not asked for any more" } as const;
const cur = (x: Share) => x.currency ?? "USD";

/** Pay one share: from my wallet when it holds enough, or on the payment page. */
export function PayShareSheet({ share, config, forName, onClose, onPaid }: {
  share: Share; config: PayConfig; /** Whose share, when it is not mine. */ forName?: string; onClose: () => void; onPaid: () => void;
}) {
  const [method, setMethod] = useState<PayMethod>(() => firstMethod(config));
  const wallet = useApi(() => payments.myWallet(cur(share)), [share.contribution_id]);
  const { busy, err, run } = useAction();
  const go = useOpenCheckout();
  const amount = moneyText(share.amount_minor, cur(share));
  const min = config.currencies.find((c) => c.code === cur(share))?.min_topup_minor ?? 0;
  const enough = (wallet.data?.balance_minor ?? 0) >= share.amount_minor;
  return (
    <BottomSheet open onClose={onClose} title={forName ? `Pay ${amount} for ${forName}` : `Pay your share: ${amount}`}
      description={`${share.plan_name ?? "Split plan"}, ${monthText(share.period)}. The money goes to the group's wallet.`}>
      <div className="stack">
        {forName && <p className="small" style={{ margin: 0 }}>This is a gift: {forName} will be told that a share was covered, and the group sees who paid.</p>}
        <section className="stack" aria-label="From my wallet">
          <p className={s.label}>From my wallet</p>
          <p className="small muted" style={{ margin: 0 }}>{wallet.data ? `It holds ${moneyText(wallet.data.balance_minor, wallet.data.currency)}${enough ? "" : ", not enough for this share"}.` : wallet.error ? "Your wallet could not be read." : "Looking at your wallet…"}</p>
          <button type="button" className={`btn${enough ? " btn-primary" : ""}`} disabled={!enough || busy || config.paused}
            onClick={() => run(async () => { await payments.payShareFromWallet(share.contribution_id); toast(`${amount} paid from your wallet.`); onPaid(); })}>Pay {amount} from my wallet</button>
        </section>
        <section className="stack" aria-label="On the payment page">
          <p className={s.label}>On the payment page</p>
          <MethodChoice config={config} value={method} onChange={setMethod} />
          {share.amount_minor < min && <p className="small muted" style={{ margin: 0 }}>The payment partner takes no less than {moneyText(min, cur(share))}. You would pay that; the difference stays in the group&rsquo;s wallet.</p>}
          <button type="button" className={`btn${enough ? "" : " btn-primary"}`} disabled={busy || !canPay(config)}
            onClick={() => run(async () => go((await payments.payShare(share.contribution_id, method)).url))}>Continue to the payment page</button>
          {!canPay(config) && <p className="small muted" style={{ margin: 0 }}>{config.paused ? "Payments are paused right now." : "Top-ups are not set up here yet."}</p>}
        </section>
        <Problem text={err} />
      </div>
    </BottomSheet>
  );
}

/** What I still owe, across all my groups. Shows nothing when that is nothing. */
export function MyShares({ config, onPaid }: { config: PayConfig; onPaid: () => void }) {
  const list = useApi(() => payments.myShares(), []);
  const [paying, setPaying] = useState<Share | null>(null);
  if (list.error) return <Problem text={`Your open shares could not be loaded: ${list.error}`} />;
  if (!list.data?.length) return null;
  return (
    <section className={`card stack ${s.card}`} aria-label="Shares to pay">
      <h2>Shares to pay</h2>
      <ul className={s.rows}>
        {list.data.map((x) => (
          <li key={x.contribution_id} className={s.row}>
            <div className={s.what}><p>{x.plan_name ?? "Split plan"}</p><p className={s.meta}>{x.group_name ? `${x.group_name} · ` : ""}{monthText(x.period)}{x.pool_requested ? " · the shared pool was asked to cover it" : ""}</p></div>
            <div className={s.money}><p className={s.num}>{moneyText(x.amount_minor, cur(x))}</p></div>
            <div className={s.rowActs}><button type="button" className="btn btn-sm btn-primary" aria-label={`Pay my share of ${x.plan_name ?? "the plan"}, ${monthText(x.period)}`} onClick={() => setPaying(x)}>Pay</button></div>
          </li>
        ))}
      </ul>
      {paying && <PayShareSheet share={paying} config={config} onClose={() => setPaying(null)} onPaid={() => { setPaying(null); list.reload(); onPaid(); }} />}
    </section>
  );
}

/** Who has paid in this group, month by month. */
export function GroupShares({ groupId, people, admin, archived, config, onChange }: {
  groupId: string; people: People; admin: boolean; archived: boolean; config: PayConfig; onChange: () => void;
}) {
  const list = useApi(() => payments.shares(groupId), [groupId]);
  const [paying, setPaying] = useState<Share | null>(null);
  const { busy, err, run } = useAction();
  const again = () => { list.reload(); onChange(); };
  return (
    <section className="stack" aria-label="Who has paid">
      <Async state={list} skeleton="row" skeletonCount={3} empty={(d) => d.length === 0}
        emptyState={<EmptyState compact glyph="group" title="Nobody owes anything" text={admin ? "Set up a split plan first. Its shares are asked for once a month." : "When a group admin sets up a split plan, the shares show here."} />}>
        {(rows) => (
          <div className="stack">
            {[...new Set(rows.map((r) => r.period))].map((period) => {
              const of = rows.filter((r) => r.period === period);
              const asked = of.filter((r) => r.status !== "cancelled");
              return (
                <section key={period} aria-label={monthText(period)}>
                  <h2 className={s.month}>{monthText(period)}</h2>
                  <p className={s.sum}>{asked.filter((r) => r.status !== "open").length} of {asked.length} settled</p>
                  <ul className={s.rows}>
                    {of.map((r) => <ShareRow key={r.contribution_id} r={r} people={people} admin={admin} archived={archived} onPay={() => setPaying(r)} onChange={again} />)}
                  </ul>
                </section>
              );
            })}
          </div>
        )}
      </Async>
      <Problem text={err} />
      {admin && !archived && <div className={s.acts}><button type="button" className="btn btn-sm" disabled={busy} onClick={() => run(async () => {
        const r = await payments.openMonth(groupId);
        toast(r.opened ? `${r.opened} ${r.opened === 1 ? "share" : "shares"} asked for in ${monthText(r.period)}.` : `Every share of ${monthText(r.period)} was already asked for.`);
        again();
      })}>Ask for this month&rsquo;s shares now</button><span className="small muted">Agora also does this by itself once a month. Nobody is asked twice.</span></div>}
      {paying && <PayShareSheet share={paying} config={config} forName={paying.user_id === people.me ? undefined : people.name(paying.user_id)} onClose={() => setPaying(null)} onPaid={() => { setPaying(null); again(); }} />}
    </section>
  );
}

function ShareRow({ r, people, admin, archived, onPay, onChange }: { r: Share; people: People; admin: boolean; archived: boolean; onPay: () => void; onChange: () => void }) {
  const { busy, err, run } = useAction();
  const mine = r.user_id === people.me, who = people.name(r.user_id), amount = moneyText(r.amount_minor, cur(r));
  const by = r.status === "paid" && r.paid_by !== r.user_id ? (r.paid_by && people.list.some((p) => p.id === r.paid_by) ? `Covered by ${people.name(r.paid_by).replace("You", "you")}` : "Covered by someone else") : null;
  return (
    <li className={s.row}>
      <div className={s.what}>
        <p>{who} <StatusTag status={r.status === "open" ? "pending" : r.status} label={LABEL[r.status]} /></p>
        <p className={s.meta}>{r.plan_name ?? "Split plan"}{by ? ` · ${by}` : ""}{r.pool_requested ? " · Agora staff are deciding whether the shared pool covers it" : ""}</p>
      </div>
      <div className={s.money}><p className={s.num}>{amount}</p></div>
      {r.status === "open" && (
        <div className={s.rowActs}>
          <button type="button" className={`btn btn-sm${mine ? " btn-primary" : ""}`} aria-label={mine ? `Pay my share of ${amount}` : `Pay ${amount} for ${who}`} onClick={onPay}>{mine ? "Pay" : "Pay for them"}</button>
          {admin && <ConfirmButton label="Waive" danger={false} disabled={busy} yesLabel="Waive it" question={`Stop asking ${mine ? "yourself" : who} for ${amount}? Nobody else pays more, so the group's wallet gets less.`}
            onConfirm={() => run(async () => { await payments.waiveShare(r.contribution_id); toast("Waived."); onChange(); })} />}
          {admin && !archived && !r.pool_requested && <ConfirmButton label="Ask the shared pool" danger={false} disabled={busy} yesLabel="Ask" question={`Ask Agora staff to pay this ${amount} from the shared pool of donations?`}
            onConfirm={() => run(async () => { await payments.askPool(r.contribution_id); toast("Asked. You will be told what staff decide."); onChange(); })} />}
        </div>
      )}
      {err && <div className={s.rowActs}><Problem text={err} /></div>}
    </li>
  );
}
