/** In-memory mock of the escrow routes. No money moves (none does in the real API either). It follows the real rules
 * closely enough to walk every screen; the server's own tests are the authority on the rules. */
import type { Deal, DealIn, FeeLine, Milestone, TermChange } from "../escrowTypes";
import { at, NAMES, seedDeals, type MockDeal } from "./escrowSeed";

type Obj = Record<string, unknown>;
type Res = { hit: boolean; out?: unknown; status?: number; error?: string };
const NOTICE = "Agora never holds or moves funds. Cards: payment on acceptance (the processor holds the money in the seller's own account; this is not escrow). This is not legal, tax or financial advice.";
const ADDRESS = "bcrt1qrp33g0q5c5txsp9arysrx4k6zdkfs4nce4xj0gdcccefvpysxf3qzf4jry";
const PRE = ["draft", "proposed", "accepted"];
const LIVE = ["funded", "in_progress"];
const SETTLED = ["released", "refunded", "split"];

let deals = seedDeals();
let n = 0;
const looked = new Set<string>();
export function resetEscrow(): void { deals = seedDeals(); n = 0; looked.clear(); }

const ok = (out: unknown): Res => ({ hit: true, out });
const no = (status: number, error: string): Res => ({ hit: true, status, error });
const roleOf = (d: Deal, me: string) => (d.buyer_id === me ? "buyer" : d.seller_id === me ? "seller" : d.arbiter?.user_id === me && d.arbiter.status !== "declined" ? "arbiter" : null);
const fee = (minor: number, bps: number) => Math.floor((minor * bps + 5000) / 10000);
const open = (d: Deal) => (d.milestones ?? []).filter((m) => !SETTLED.includes(m.state)).reduce((s, m) => s + m.amount_minor, 0);
const digest = (d: Deal) => `v${JSON.stringify([d.title, d.description, d.total_minor, d.currency, d.card, d.arbiter?.user_id, (d.milestones ?? []).map((m) => [m.description, m.amount_minor, m.condition, m.deadline])]).length}-${d.updated_at}`;

function view(d: MockDeal, me: string) {
  const role = roleOf(d, me);
  const rest: Partial<MockDeal> = { ...d };
  delete rest.log;
  return { ...rest, your_role: role, notice: NOTICE, people: NAMES, open_minor: open(d), fee_mode: d.rail === "card" && !d.buyer_group_id ? "invoice" as const : "taken" as const, fees: role === "seller" ? feesOf(d) : [], terms_digest: digest(d),
    settlement: role === "arbiter" ? null : d.settlement ?? null, funding_vote: role === "buyer" ? d.funding_vote ?? null : null };
}
/** One line per paid step, for card deals that are not paid from a group's wallet. */
function feesOf(d: MockDeal): FeeLine[] {
  if (d.rail !== "card" || d.buyer_group_id) return [];
  return (d.milestones ?? []).filter((m) => SETTLED.includes(m.state) && m.payout?.fee).map((m) => ({ id: `fee_${m.id}`, deal_id: d.id, milestone_id: m.id, amount_minor: m.payout!.fee!, currency: d.currency,
    status: "due", mode: "invoice", invoice_ref: null, at: d.updated_at ?? null, changed_at: null }));
}
function row(d: MockDeal, me: string) {
  const role = roleOf(d, me)!;
  const st = (d.milestones ?? []).map((m) => m.state);
  const turn = role === "arbiter" ? d.arbiter?.status === "nominated" || d.state === "disputed" : d.state === "draft" || (d.state === "proposed" && !(role === "buyer" ? d.buyer_signed : d.seller_signed))
    || (d.state === "accepted" && role === "buyer") || (!!d.settlement && d.settlement.by_role !== role) || st.includes("payout_failed") || (d.spends ?? []).some((s) => s.status === "pending" && s.needs.includes(role) && !s.signed.includes(role)) || (LIVE.includes(d.state) && st.includes(role === "seller" ? "pending" : "delivered"));
  return { id: d.id, title: d.title, state: d.state, total_minor: d.total_minor, currency: d.currency, rail: d.rail, buyer_id: d.buyer_id, seller_id: d.seller_id, your_role: role, outcome: d.outcome ?? null,
    buyer_group_id: d.buyer_group_id ?? null, updated_at: d.updated_at, with_name: NAMES[role === "buyer" ? d.seller_id : d.buyer_id ?? ""]?.name ?? "", your_turn: turn };
}
const steps = (list: DealIn["milestones"]): Milestone[] => list.map((m, i) => ({ id: `ms_${++n}_${i}`, position: i, amount_minor: Number(m.amount_minor), description: m.description ?? "", condition: m.condition ?? "both_sign_off", params: m.params ?? {}, deadline: m.deadline ?? null, state: "pending", evidence: null, payout: {} }));

/** Settle one step: whole to the seller, or divided. Moves the deal on when nothing is left. */
function settle(d: MockDeal, m: Milestone, bps: number, say: (a: string, by: string, data?: Obj) => void) {
  const buyer = Math.floor((m.amount_minor * bps) / 10000), f = fee(m.amount_minor - buyer, d.fee_bps ?? 0);
  const separate = d.rail === "card" && !d.buyer_group_id;
  m.payout = { outcome: bps === 0 ? "release" : bps === 10000 ? "refund" : "split", status: "paid", gross: m.amount_minor, fee: f, buyer_refund: buyer, seller_net: m.amount_minor - buyer - (separate ? 0 : f) };
  m.state = bps === 0 ? "released" : bps === 10000 ? "refunded" : "split";
  say(bps === 0 ? "milestone_released" : bps === 10000 ? "milestone_refunded" : "milestone_settled", "system", { milestone_id: m.id });
  if ((d.milestones ?? []).every((x) => SETTLED.includes(x.state))) {
    d.outcome = bps === 10000 ? "refunded" : bps === 0 ? "released" : "split";
    d.state = "closed";
    say("closed", "system");
  }
}
function diff(a: Deal, b: Deal): TermChange[] {
  const out: TermChange[] = [];
  const put = (field: string, before: unknown, after: unknown) => { if (JSON.stringify(before ?? "") !== JSON.stringify(after ?? "")) out.push({ field, before: before ?? null, after: after ?? null }); };
  put("title", a.title, b.title); put("description", a.description, b.description); put("currency", a.currency, b.currency); put("total_minor", a.total_minor, b.total_minor);
  for (const k of ["deliverable", "licence", "review_window_hours", "grace_hours", "delivery_deadline"] as const) put(`card.${k}`, a.card?.[k], b.card?.[k]);
  const x = a.milestones ?? [], y = b.milestones ?? [];
  for (let i = 0; i < Math.max(x.length, y.length); i++) {
    if (!x[i] || !y[i]) put(`milestones.${i}`, x[i], y[i]);
    else for (const k of ["amount_minor", "description", "condition", "deadline"] as const) put(`milestones.${i}.${k}`, x[i]![k], y[i]![k]);
  }
  return out;
}

export function escrowMock(method: string, path: string, body: unknown, me: string): Res {
  if (!path.startsWith("/escrow/")) return { hit: false };
  const b = (body ?? {}) as Obj;
  if (method === "GET" && path === "/escrow/options") {
    return ok({ card_currencies: ["USD", "EUR", "GBP", "CAD"], title_transfer: true, rails: ["card", "crypto"], bitcoin_network: "regtest", fee_bps: 300, max_deal_minor: 1_000_000, identity_check_from_minor: 100_000, max_milestones: 50,
      purposes: ["analysis", "other"], conditions: ["both_sign_off", "hash_match", "deadline", "seal_unsealed", "referee_check", "score_threshold"], review_window_hours: 72, grace_hours: 24, arbiter_days: 14, max_change_rounds: 3 });
  }
  if (method === "GET" && path === "/escrow/fees") {
    const lines = deals.filter((d) => d.seller_id === me).flatMap((d) => feesOf(d).map((f) => ({ ...f, deal_title: d.title })));
    const totals = [...new Set(lines.map((f) => `${f.currency}|${f.status}`))].map((k) => { const [currency, status] = k.split("|"); const x = lines.filter((f) => f.currency === currency && f.status === status); return { currency, status, amount_minor: x.reduce((s, f) => s + f.amount_minor, 0), count: x.length }; });
    return ok({ totals, lines });
  }
  if (method === "GET" && path === "/escrow/deals") return ok(deals.filter((d) => roleOf(d, me)).map((d) => row(d, me)));
  if (method === "POST" && path === "/escrow/deals") {
    const x = b as unknown as DealIn;
    const ms = steps(x.milestones ?? []);
    const d: MockDeal = { id: `deal_${++n}${Date.now()}`, state: "draft", title: String(x.title), description: x.description ?? "", rail: x.rail ?? "card", currency: x.currency ?? "USD", total_minor: ms.reduce((s, m) => s + m.amount_minor, 0),
      fee_bps: 300, buyer_id: x.buyer_id ?? me, buyer_group_id: x.buyer_group_id ?? null, seller_id: String(x.seller_id), created_by: me, buyer_signed: false, seller_signed: false, updated_at: at(0),
      arbiter: x.arbiter_id ? { user_id: x.arbiter_id, status: "nominated" } : null, network: x.rail === "crypto" ? "regtest" : null, card: x.card ?? null, milestones: ms, log: [{ action: "created", by: "buyer", user: me, at: at(0) }] };
    deals.unshift(d);
    return ok(view(d, me));
  }
  const m = /^\/escrow\/deals\/([^/]+)(?:\/(.*))?$/.exec(path);
  if (!m) return { hit: false };
  const d = deals.find((x) => x.id === m[1]);
  const role = d && roleOf(d, me);
  if (!d || !role) return no(404, "deal not found");
  return one(d, role, method, m[2] ?? "", b, me);
}

const practice = (d: MockDeal, role: string) => ({ deal_id: d.id, title: d.title, amount_minor: d.total_minor, currency: d.currency, state: d.state, your_role: role,
  payable: role === "buyer" && d.state === "accepted" && !!d.payment_open, payout_ready: !!d.payout_ready });

function one(d: MockDeal, role: string, method: string, sub: string, b: Obj, me: string): Res {
  const say = (action: string, by: string, data?: Obj) => { d.updated_at = new Date().toISOString(); d.log.push({ action, by, user: by === role ? me : undefined, at: d.updated_at, data }); };
  const back = (action?: string, data?: Obj) => { if (action) say(action, role, data); return ok(view(d, me)); };
  const party = role === "buyer" || role === "seller";
  if (method === "GET" && sub === "practice-payment") return party && d.rail === "card" && !d.buyer_group_id ? ok(practice(d, role)) : no(404, "deal not found");
  if (method === "GET") return read(d, sub, me);
  if (!party && !sub.startsWith("arbiter/")) return no(403, "only the buyer or the seller can do this");
  if (method === "PATCH" && sub === "terms") {
    if (!PRE.includes(d.state)) return no(409, "the deal is already paid");
    const before = structuredClone(d) as Deal;
    Object.assign(d, { ...("title" in b ? { title: b.title } : {}), ...("description" in b ? { description: b.description } : {}), ...("currency" in b ? { currency: b.currency } : {}), ...("card" in b ? { card: { ...d.card, ...(b.card as Obj) } } : {}) });
    if (b.milestones) { d.milestones = steps(b.milestones as DealIn["milestones"]); d.total_minor = d.milestones.reduce((s, x) => s + x.amount_minor, 0); }
    const changes = diff(before, d);
    if (changes.length && d.state !== "draft") { d.last_change = { by_role: role, at: at(0), changes }; d.buyer_signed = d.seller_signed = false; d.state = "proposed"; }
    return back("terms_changed", { changes });
  }
  if (method !== "POST") return { hit: false };
  if (sub === "propose") { d.state = "proposed"; return back("proposed"); }
  if (sub === "cancel") {
    if (!PRE.includes(d.state)) return no(409, "cannot cancel after funding");
    d.state = "cancelled";
    return back("cancelled", { reason: b.reason });
  }
  if (sub === "sign") {
    if (b.terms_digest && b.terms_digest !== digest(d)) return no(409, "the terms changed since you opened this page; read them again");
    if (role === "buyer") d.buyer_signed = true; else d.seller_signed = true;
    say("signed", role);
    if (d.buyer_signed && d.seller_signed) { d.state = "accepted"; say("accepted", "system"); }
    return back();
  }
  if (sub === "funding-vote") { d.funding_vote = { id: `vote_${++n}`, status: "open", fits: true, tally: { yes: 1, no: 0 } }; say("funding_vote_proposed", role); return ok(d.funding_vote); }
  if (sub === "fund") {
    if (role !== "buyer") return no(403, "only the buyer funds");
    if (d.state !== "accepted") return no(409, "both sides have to sign first");
    const out = { deal_id: d.id, rail: d.rail, amount_minor: d.total_minor, currency: d.currency };
    if (d.rail === "crypto") { d.keys_fixed = true; return ok({ ...out, state: d.state, address: d.address }); }
    if (d.buyer_group_id && !(d.funding_vote?.status === "passed" && b.vote_id === d.funding_vote.id)) return no(403, "the group has to vote first");
    if (!d.buyer_group_id) { d.payment_open = true; return ok({ ...out, state: d.state, checkout_url: `/escrow/practice/${d.id}` }); }
    d.state = "funded"; // the group's wallet pays at once
    say("funded", "system");
    return ok({ ...out, state: d.state });
  }
  if (sub === "practice-payment") {
    if (role !== "buyer") return no(404, "deal not found");
    if (d.state === "accepted" && !d.payment_open) return no(409, "this deal is not waiting for a card payment");
    if (d.state === "accepted" && b.outcome === "paid") { d.state = "funded"; say("funded", "system"); }
    else if (d.state === "accepted") say("funding_failed", "system");
    return ok(practice(d, role));
  }
  if (sub === "pubkey") {
    const keys = { ...(d.pubkeys ?? { buyer: null, seller: null, arbiter: null }), [role]: String(b.pubkey) };
    d.pubkeys = keys;
    if (b.payout_address) { d.payout_address_set = { buyer: false, seller: false, ...d.payout_address_set, [role]: true }; d.your_payout_address = String(b.payout_address); }
    if (keys.buyer && keys.seller && keys.arbiter) d.address = ADDRESS;
    return back("pubkey_set");
  }
  if (sub === "payout-address") { d.your_payout_address = String(b.payout_address); d.payout_address_set = { buyer: false, seller: false, ...d.payout_address_set, [role]: true }; return back("payout_address_set"); }
  if (sub === "seller-account") { d.payout_ready = true; say("seller_account_set", role); return ok({ deal_id: d.id, account: "acct_mock", onboarding_url: `/escrow/practice/${d.id}` }); }
  if (sub === "check-funding") {
    if (!d.address) return no(400, "no address for this deal");
    if (d.deposit) { d.deposit = { seen_minor: d.total_minor, confirmed_minor: d.total_minor, checked_at: at(0) }; d.state = "funded"; return back("funded"); }
    d.deposit = { seen_minor: 0, confirmed_minor: 0, checked_at: at(0) };
    return back();
  }
  if (sub === "arbiter") { d.arbiter = { user_id: String(b.arbiter_id), status: "nominated" }; d.buyer_signed = d.seller_signed = false; if (d.state === "accepted") d.state = "proposed"; say("arbiter_nominated", role); return ok({ deal_id: d.id }); }
  if (sub === "arbiter/draw") { const c = ["u_noor", "u_tomas", "u_ines"]; d.arbiter_draw = { candidates: c, available: c, you_struck: null, done: false }; say("arbiter_draw_proposed", role); return ok({ candidates: c }); }
  if (sub === "arbiter/strike") {
    const x = d.arbiter_draw!;
    const left = x.available.filter((c) => c !== b.candidate_id);
    d.arbiter_draw = { ...x, you_struck: String(b.candidate_id), available: left.slice(1), done: true }; // the other side strikes at once here
    d.arbiter = { user_id: left[1]!, status: "nominated" };
    say("arbiter_struck", role);
    return ok({ deal_id: d.id });
  }
  if (sub === "arbiter/respond") {
    if (role !== "arbiter") return no(404, "deal not found");
    d.arbiter!.status = b.accept ? "accepted" : "declined";
    if (b.pubkey) d.pubkeys = { ...(d.pubkeys ?? { buyer: null, seller: null, arbiter: null }), arbiter: String(b.pubkey) };
    say(b.accept ? "arbiter_accepted" : "arbiter_declined", "arbiter");
    return ok({ deal_id: d.id });
  }
  if (sub === "arbiter/decide") {
    if (role !== "arbiter" || d.state !== "disputed") return no(409, "the arbiter decides only on a disputed deal");
    decide(d, b.outcome === "pay_seller" ? 0 : b.outcome === "refund_buyer" ? 10000 : Number(b.buyer_bps), "arbiter", say);
    return ok({ deal_id: d.id });
  }
  if (sub === "start") { d.state = "in_progress"; return back("started"); }
  return later(d, role, sub, b, say, back);
}

function decide(d: MockDeal, bps: number, by: string, say: (a: string, by: string, data?: Obj) => void) {
  if (d.dispute) d.dispute = { ...d.dispute, open: false, decider: null, can_withdraw: false, resolution: { buyer_bps: bps, seller_bps: 10000 - bps, by } };
  say("resolution_applied", "system", { buyer_bps: bps });
  for (const x of (d.milestones ?? []).filter((y) => !SETTLED.includes(y.state))) settle(d, x, bps, say);
  d.settlement = null;
}

function later(d: MockDeal, role: string, sub: string, b: Obj, say: (a: string, by: string, data?: Obj) => void, back: (a?: string, data?: Obj) => Res): Res {
  const note = () => ({ role, text: String(b.statement ?? ""), file_hashes: (b.file_hashes as string[]) ?? [], yours: true, at: at(0) });
  if (sub === "dispute") {
    if (!LIVE.includes(d.state)) return no(409, "only a paid deal can be disputed");
    const arb = d.arbiter?.status === "accepted";
    d.state = "disputed";
    d.dispute_id = `dsp_${++n}`;
    d.dispute = { id: d.dispute_id, via: arb ? "arbiter" : "local", open: true, opened_by_role: role, opened_at: at(0), decide_by: arb ? at(24 * 14) : null, decider: arb ? "arbiter" : "staff", can_withdraw: true, resolution: null, notes: [note()] };
    say("disputed", role);
    return ok({ dispute_id: d.dispute_id });
  }
  if (sub === "dispute/notes") { d.dispute!.notes.push(note()); return back("dispute_note"); }
  if (sub === "dispute/withdraw") { d.state = "in_progress"; d.dispute = null; d.dispute_id = null; return back("dispute_withdrawn"); }
  if (sub === "settlement") { d.settlement = { id: `off_${++n}`, by_role: role as "buyer" | "seller", buyer_bps: Number(b.buyer_bps), open_minor: open(d), note: String(b.note ?? ""), at: at(0) }; return back("settlement_offered", { buyer_bps: b.buyer_bps }); }
  if (sub === "settlement/withdraw") { const mine = d.settlement?.by_role === role; d.settlement = null; return back(mine ? "settlement_withdrawn" : "settlement_declined"); }
  if (sub === "settlement/accept") {
    if (d.settlement?.id !== b.offer_id) return no(409, "this offer is no longer on the table; reload the deal");
    say("settlement_agreed", role);
    decide(d, d.settlement!.buyer_bps, "parties", say);
    return back();
  }
  if (sub === "recover-deposit") return back("leftover_refund_prepared");
  const sp = /^spends\/([^/]+)\/(sign|rebuild)$/.exec(sub);
  if (sp) {
    const s = d.spends?.find((x) => x.psbt_id === sp[1]);
    if (!s) return no(404, "payment not found");
    if (sp[2] === "rebuild") { s.signed = []; return back("spend_rebuilt"); }
    if (!/^cHNidP/.test(String(b.psbt))) return no(400, "this is not a signed payment file (PSBT)");
    s.signed = [...s.signed, role];
    say("spend_signed", role);
    if (s.signed.length >= 2) {
      s.status = "confirmed";
      s.txid = "4d3c2b1a".repeat(8);
      for (const x of (d.milestones ?? []).filter((y) => s.milestone_ids.includes(y.id))) { settle(d, x, 0, say); x.payout = { ...x.payout, txid: s.txid }; }
    }
    return back();
  }
  const mm = /^milestones\/([^/]+)\/(deliver|approve|request-changes|release-on-check|retry-payout)$/.exec(sub);
  const ms = mm && d.milestones?.find((x) => x.id === mm[1]);
  if (!mm) return { hit: false };
  if (!ms) return no(404, "milestone not found");
  const ev = ms.evidence ?? {};
  if (mm[2] === "deliver") {
    if (d.state === "funded") d.state = "in_progress";
    ms.state = "delivered";
    ms.evidence = { ...ev, note: String(b.note ?? ""), sha256: (b.file_hashes as string[]) ?? [], delivered_at: at(0) };
    const auto = ms.condition === "hash_match", right = !auto || ms.evidence.sha256!.includes(String(ms.params?.sha256));
    ms.check = { automatic: auto, passed: right, why: right ? "" : "the delivered file is not the agreed one" };
    ms.auto_release_at = at(d.card?.review_window_hours ?? 72);
    ms.auto_refund_at = null;
    return back("delivered", { milestone_id: ms.id });
  }
  if (mm[2] === "request-changes") {
    ms.state = "pending";
    ms.evidence = { ...ev, rounds: Number(ev.rounds ?? 0) + 1, changes: [...(ev.changes ?? []), { note: String(b.note), at: at(0) }], changes_due: at(72) };
    return back("changes_requested", { milestone_id: ms.id });
  }
  if (mm[2] === "retry-payout") say("payout_retry", role, { milestone_id: ms.id });
  else say("release_approved", role, { milestone_id: ms.id });
  settle(d, ms, 0, say);
  return back();
}

function read(d: MockDeal, sub: string, me: string): Res {
  if (!sub) {
    const v = d.funding_vote; // the group votes while you look away: open on the first look, passed on the next
    if (v?.status === "open") d.funding_vote = looked.has(v.id) ? { ...v, status: "passed", tally: { yes: 4, no: 1 } } : v;
    if (v) looked.add(v.id);
    return ok(view(d, me));
  }
  if (sub === "audit") return ok(d.log.map((x) => ({ action: x.action, from: null, to: x.to ?? null, by: x.by, actor_id: x.user ?? null, yours: x.user === me, data: x.data ?? {}, at: x.at })));
  if (sub === "receipts") {
    const out: Obj[] = [];
    const funded = d.log.find((x) => x.action === "funded");
    const base = { currency: d.currency, ref: null, at: d.updated_at };
    if (funded) out.push({ ...base, kind: "funding", amount_minor: d.total_minor, fee_minor: 0, status: "paid", milestone_id: null, at: funded.at });
    for (const m of d.milestones ?? []) {
      const p = m.payout ?? {};
      if (!p.outcome) continue;
      const status = d.rail === "crypto" && !p.txid ? "pending" : p.status ?? "paid";
      if (p.buyer_refund) out.push({ ...base, kind: "refund", amount_minor: p.buyer_refund, fee_minor: 0, status, milestone_id: m.id });
      if (p.seller_net) out.push({ ...base, kind: "release", amount_minor: p.seller_net, fee_minor: p.fee ?? 0, fee_invoiced: d.rail === "card" && !d.buyer_group_id, status, milestone_id: m.id, ref: p.txid ?? null });
    }
    return ok(out);
  }
  if (sub === "evidence-pack") return ok({ deal_card: view(d, me), audit_trail: d.log, notice: "Generated from Agora's audit trail. Not legal advice." });
  const s = /^spends\/([^/]+)$/.exec(sub);
  const spend = s && d.spends?.find((x) => x.psbt_id === s[1]);
  return spend ? ok({ ...spend, psbt: "cHNidP8BAA==" }) : no(404, "not found");
}
