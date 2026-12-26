/** In-memory mock of /v1/payments (router.py, plan_routes.py, staff_routes.py): wallets with a real running balance, practice
 * checkouts, split plans, monthly shares and the shared pool. Every flow of the money screens can be walked. */
import { allocate, moneyText, plainAmount } from "@/lib/money";
import { mockFeatures } from "./features";
import type { Entry, EntryKind, PayMode, Plan, PlanIn, Share, Topup } from "@/lib/api/payments";

type Obj = Record<string, unknown>;
type Res = { hit: boolean; out?: unknown; status?: number; error?: string };
interface W { wallet_id: string; owner_kind: string; owner_id: string; currency: string; low_threshold_minor: number; grace_days: number; low_since: string | null }
type C = Omit<Topup, "mine" | "state"> & { paid: boolean };
type E = Entry & { wallet_id: string };
type P = Omit<Plan, "amounts" | "left_member_ids" | "uncovered_minor" | "next_charge_date" | "active" | "currency">;

const DAY = 86_400_000;
const NOTICE = "Funds are held by the licensed payment partner (Stripe) or by the group's own BTCPay store, not by Agora. Top-ups happen on the web.";
const MODE_TEXT: Record<PayMode, string> = {
  simulated: "Practice payments: nothing is charged and no real money moves.",
  test: "Test payments: the payment partner is in test mode, so no real money moves.", live: "",
  unavailable: "Top-ups are not set up on this server yet.",
};
const GROUPS: Record<string, { name: string; admin: string; members: string[]; vote: boolean }> = {
  g_bayes: { name: "Bayesian Methods Reading Group", admin: "u_ada", members: ["u_ada", "u_lin", "u_sofia"], vote: false },
  g_plankton: { name: "Plankton Modelling", admin: "u_kwame", members: ["u_ada", "u_kwame"], vote: true },
};
const month = (d = new Date()) => d.toISOString().slice(0, 7);
const lastMonth = () => { const d = new Date(); return month(new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() - 1, 1))); };
const nextFirst = () => { const d = new Date(); return new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 1)).toISOString().slice(0, 10); };
const ago = (days: number) => new Date(Date.now() - days * DAY).toISOString();

let n = 0;
let wallets: W[] = [];
let entries: E[] = [];
let checkouts: C[] = [];
let plans: P[] = [];
let shares: Share[] = [];
let mode: PayMode = "simulated";
let paused = false;

/** Tests: what the server says about itself. In a browser: localStorage "agora.mockPayments" = live | test | unavailable | paused. */
export function setMockPayments(o: { mode?: PayMode; paused?: boolean }): void {
  mode = o.mode ?? mode;
  paused = o.paused ?? paused;
}
function state(): { mode: PayMode; paused: boolean } {
  let raw: string | null = null;
  try { raw = typeof window !== "undefined" ? window.localStorage.getItem("agora.mockPayments") : null; } catch { /* no storage */ }
  return { mode: raw && raw in MODE_TEXT ? (raw as PayMode) : mode, paused: paused || raw === "paused" };
}

const bal = (id: string) => entries.filter((x) => x.wallet_id === id).reduce((a, x) => a + x.amount_minor, 0);
function wallet(kind: string, owner: string, currency = "USD"): W {
  let w = wallets.find((x) => x.owner_kind === kind && x.owner_id === owner && x.currency === currency);
  if (!w) wallets.push(w = { wallet_id: `w_${owner}_${currency}`.toLowerCase(), owner_kind: kind, owner_id: owner, currency, low_threshold_minor: 0, grace_days: 7, low_since: null });
  return w;
}
function post(w: W, kind: EntryKind, amount: number, memo: string, at = new Date().toISOString(), source = "") {
  entries.push({ entry_id: `en_${++n}`, transaction_id: `tx_${n}`, wallet_id: w.wallet_id, kind, amount_minor: amount, currency: w.currency, memo, source, created_at: at, balance_after_minor: bal(w.wallet_id) + amount });
  const low = bal(w.wallet_id) < w.low_threshold_minor;
  w.low_since = low ? w.low_since ?? new Date().toISOString() : null;
}
function checkout(w: W, payer: string, amount: number, over: Partial<C> = {}): C {
  const id = `co_${++n}`;
  const c: C = { checkout_id: id, wallet_id: w.wallet_id, amount_minor: amount, currency: w.currency, method: "card", status: "pending", paid: false, refunded_minor: 0,
    disputed_minor: 0, dispute_state: "", payer_user_id: payer, contribution_id: null, simulated: true, url: `/payments/practice/fake_cs_${id}`, created_at: new Date().toISOString(), ...over };
  checkouts.push(c);
  return c;
}

export function resetPayments(): void {
  n = 0; entries = []; checkouts = []; wallets = []; mode = "simulated"; paused = false;
  const mine = wallet("user", "u_ada", "CAD"), usd = wallet("user", "u_ada"), g = wallet("group", "g_bayes", "CAD"), pool = wallet("pool", "shared");
  wallet("group", "g_plankton");
  post(mine, "credit", 5000, "Top-up", ago(40)); post(mine, "charge", -500, "Survey: How do you share negative results?", ago(33));
  post(mine, "transfer", -1500, "Share of Shared workspace", ago(28)); post(usd, "credit", 1000, "Top-up", ago(20));
  post(g, "credit", 4500, "Shares", ago(45)); post(g, "charge", -3200, "Workspace: notebooks", ago(30)); post(g, "credit", 1500, "Share: Ada Okafor", ago(28));
  post(g, "credit", 2000, "Top-up", ago(9)); post(g, "refund", -2000, "Refund to the payer", ago(6)); post(g, "charge", -900, "Workspace: storage", ago(2));
  g.low_threshold_minor = 3000; g.low_since = ago(2);
  post(pool, "credit", 25000, "Donation", ago(60)); post(wallet("pool", "shared", "CAD"), "credit", 8000, "Donation", ago(50));
  const done = { status: "paid", paid: true, url: "" };
  checkout(mine, "u_ada", 5000, { ...done, created_at: ago(40) });
  checkout(mine, "u_ada", 2500, { checkout_id: "co_open", url: "/payments/practice/fake_cs_co_open", created_at: ago(0.02) });
  checkout(g, "u_lin", 2000, { ...done, status: "refunded", refunded_minor: 2000, created_at: ago(9) });
  checkout(g, "u_ada", 1500, { status: "expired", url: "", created_at: ago(12) });
  plans = [
    { plan_id: "pl_1", group_id: "g_bayes", wallet_id: g.wallet_id, name: "Shared workspace", mode: "equal", monthly_amount_minor: 4500, payer_user_id: null, shares_bps: {}, status: "active", created_at: ago(70), created_by: "u_ada" },
    { plan_id: "pl_2", group_id: "g_plankton", wallet_id: wallet("group", "g_plankton").wallet_id, name: "Sensor data storage", mode: "custom", monthly_amount_minor: 2000, payer_user_id: null, shares_bps: { u_ada: 4000, u_kwame: 4000, u_gone: 2000 }, status: "active", created_at: ago(50), created_by: "u_ada" },
  ];
  shares = [];
  openPlan(plans[0]!, lastMonth()); openPlan(plans[0]!, month()); openPlan(plans[1]!, month());
  for (const s of shares) if (s.period === lastMonth()) Object.assign(s, { status: "paid", paid_by: s.user_id, paid_at: ago(28) });
  Object.assign(shares.find((s) => s.period === month() && s.user_id === "u_sofia" && s.plan_id === "pl_1")!, { status: "paid", paid_by: "u_lin", paid_at: ago(1) });
  Object.assign(shares.find((s) => s.period === month() && s.user_id === "u_lin")!, { contribution_id: "ct_ask", pool_requested: true });
}

const parts = (p: Pick<P, "mode" | "monthly_amount_minor" | "payer_user_id" | "shares_bps">, members: string[]): Record<string, number> => {
  if (p.mode === "single") return p.payer_user_id ? { [p.payer_user_id]: p.monthly_amount_minor } : {};
  const ids = p.mode === "equal" ? [...members].sort() : Object.keys(p.shares_bps).sort();
  const got = allocate(p.monthly_amount_minor, ids.map((i) => (p.mode === "equal" ? 1 : p.shares_bps[i]!)));
  return Object.fromEntries(ids.map((i, k) => [i, got[k]!]));
};
const walletOf = (id: string) => wallets.find((w) => w.wallet_id === id);
function planView(p: P): Plan {
  const members = GROUPS[p.group_id]!.members, all = parts(p, members), off = p.status === "cancelled";
  const amounts = off ? {} : Object.fromEntries(Object.entries(all).filter(([u]) => members.includes(u)));
  const opened = shares.some((s) => s.plan_id === p.plan_id && s.period === month());
  return { ...p, currency: walletOf(p.wallet_id)!.currency, active: p.status === "active", amounts, left_member_ids: off ? [] : Object.keys(all).filter((u) => !members.includes(u)),
    uncovered_minor: off ? 0 : p.monthly_amount_minor - Object.values(amounts).reduce((a, b) => a + b, 0),
    next_charge_date: p.status !== "active" ? null : opened ? nextFirst() : new Date().toISOString().slice(0, 10) };
}
function openPlan(p: P, period: string): number {
  if (shares.some((s) => s.plan_id === p.plan_id && s.period === period)) return 0;
  const v = planView(p);
  for (const [u, amt] of Object.entries(v.amounts)) shares.push({ contribution_id: `ct_${++n}`, plan_id: p.plan_id, group_id: p.group_id, wallet_id: p.wallet_id, period, user_id: u,
    amount_minor: amt, status: "open", paid_by: null, paid_at: null, pool_requested: false, currency: v.currency, plan_name: p.name });
  return Object.keys(v.amounts).length;
}
/** The server's rules, in its words. */
function planProblem(b: PlanIn, members: string[]): string | null {
  if (!Number.isInteger(b.monthly_amount_minor) || b.monthly_amount_minor <= 0) return "amount must be a positive number of cents";
  if (b.mode === "single" && !members.includes(b.payer_user_id ?? "")) return "single mode needs a payer who is a group member";
  if (b.mode !== "custom") return null;
  const v = Object.entries(b.shares_bps ?? {});
  if (!v.length) return "custom mode needs shares_bps";
  if (v.some(([, x]) => x <= 0)) return "each share must be a positive integer number of basis points";
  if (v.reduce((a, [, x]) => a + x, 0) !== 10_000) return "shares_bps must sum to 10000";
  return v.every(([u]) => members.includes(u)) ? null : "every share holder must be a group member";
}

const hit = (out: unknown): Res => ({ hit: true, out });
const no = (status: number, error: string): Res => ({ hit: true, status, error });
const walletView = (w: W) => ({ ...w, balance_minor: bal(w.wallet_id), custodian: "stripe", notice: NOTICE });
function topupView(c: C, me: string): Topup {
  const { paid, ...rest } = c;
  const st = c.disputed_minor ? "disputed" : c.status === "refunded" ? "refunded" : paid ? (c.refunded_minor ? "partly_refunded" : "paid") : c.status === "expired" ? "not_completed" : "waiting";
  const mine = c.payer_user_id === me;
  return { ...rest, state: st, mine, payer_user_id: mine || c.contribution_id ? c.payer_user_id : null, url: mine && st === "waiting" ? c.url : null };
}
function settle(c: C): void {
  if (c.paid) return;
  Object.assign(c, { paid: true, status: "paid", url: "" });
  const s = shares.find((x) => x.contribution_id === c.contribution_id);
  post(walletOf(c.wallet_id)!, "credit", c.amount_minor, s ? `Share of ${s.plan_name}` : "Top-up");
  const order = purposeOf(walletOf(c.wallet_id)!);
  if (order && !orderDone(order)) Object.assign(c, { status: "refunded", refunded_minor: c.amount_minor });
  if (s?.status === "open") Object.assign(s, { status: "paid", paid_by: c.payer_user_id, paid_at: new Date().toISOString(), pool_requested: false });
}
type OrderDone = (purpose: string) => boolean;
let orderDone: OrderDone = () => false;
/** One-off payments (orders.py): the mock of the module that sells the thing says whether it could still use the money. */
export function onOrderPaid(fn: OrderDone): void { orderDone = fn; }
export function mockOrder(purpose: string, payer: string, amount: number, currency: string): { checkout_id: string; url: string } {
  const w = wallet("pool", `order:${purpose}`, currency);
  const c = checkouts.find((x) => x.wallet_id === w.wallet_id && x.status === "pending") ?? checkout(w, payer, amount);
  return { checkout_id: c.checkout_id, url: c.url! };
}
export function openOrder(purpose: string): { checkout_id: string; url: string | null; amount_minor: number; currency: string } | null {
  const w = wallets.find((x) => x.owner_id === `order:${purpose}`), c = w && checkouts.find((x) => x.wallet_id === w.wallet_id && x.status === "pending");
  return c ? { checkout_id: c.checkout_id, url: c.url ?? null, amount_minor: c.amount_minor, currency: c.currency } : null;
}
const purposeOf = (w: W) => (w.owner_id.startsWith("order:") ? w.owner_id.slice(6) : null);
function filtered(walletId: string, q: Obj): E[] {
  return entries.filter((x) => x.wallet_id === walletId && (!q.kind || x.kind === q.kind) && (!q.direction || (q.direction === "in") === x.amount_minor > 0)
    && (!q.since || x.created_at.slice(0, 10) >= String(q.since)) && (!q.until || x.created_at.slice(0, 10) <= String(q.until)))
    .sort((a, b) => b.created_at.localeCompare(a.created_at) || Number(b.entry_id.slice(3)) - Number(a.entry_id.slice(3)));
}

resetPayments();

export function paymentsMock(method: string, path: string, body: unknown, me: string, q: Obj = {}): Res {
  if (!path.startsWith("/payments/")) return { hit: false };
  const p = path.slice("/payments".length), b = (body ?? {}) as Obj, now = state();
  const at = (re: RegExp) => re.exec(p);
  const GET = method === "GET", POST = method === "POST";
  const closed = now.paused ? no(503, "Payments are paused right now. Nothing was charged.") : now.mode === "unavailable" ? no(503, "Top-ups are not set up on this server yet.") : null;
  let m: RegExpExecArray | null;
  if (p.startsWith("/admin/")) return "payments" in mockFeatures().modules ? staff(method, p, b) : no(404, "Not found");
  if (GET && p === "/config") return hit({ mode: now.mode, mode_text: MODE_TEXT[now.mode], paused: now.paused, notice: NOTICE, max_topup_minor: 1_000_000,
    methods: (["card", "crypto"] as const).map((id) => ({ id, mode: now.mode, available: now.mode !== "unavailable", mode_text: MODE_TEXT[now.mode] })),
    currencies: [["USD", 2, 50, true], ["CAD", 2, 50, true], ["EUR", 2, 50, true], ["GBP", 2, 50, true], ["JPY", 0, 100, false], ["BTC", 8, 1000, false]]
      .map(([code, exponent, min_topup_minor, offered]) => ({ code, exponent, min_topup_minor, offered })) });
  if (GET && (p === "/me/wallet" || p === "/me/wallets")) {
    if (p === "/me/wallet") return hit(walletView(wallet("user", me, String(q.currency ?? "USD"))));
    wallet("user", me);
    return hit(wallets.filter((w) => w.owner_kind === "user" && w.owner_id === me).map(walletView));
  }
  if (GET && p === "/pool") return hit(walletView(wallet("pool", "shared")));
  if (GET && p === "/me/contributions") return hit(shares.filter((s) => s.user_id === me && s.status === "open").map((s) => ({ ...s, group_name: GROUPS[s.group_id]?.name ?? "" })));
  if ((m = at(/^\/groups\/([^/]+)(\/.*)$/))) return group(method, m[1]!, m[2]!, b, me, q);
  if ((m = at(/^\/wallets\/([^/]+)\/([a-z.-]+)$/))) {
    const w = walletOf(m[1]!), what = m[2]!;
    if (!w || (w.owner_kind === "user" && w.owner_id !== me)) return no(404, "wallet not found");
    if (POST && what === "checkout") {
      if (closed) return closed;
      const amount = Number(b.amount_minor);
      if (!Number.isInteger(amount) || amount < 50) return no(400, `the smallest top-up is ${moneyText(50, w.currency)}`);
      return hit({ ...topupView(checkout(w, me, amount, { method: b.method === "crypto" ? "crypto" : "card" }), me), notice: NOTICE });
    }
    if (GET && what === "topups") return hit(checkouts.filter((c) => c.wallet_id === w.wallet_id && (w.owner_kind !== "pool" || c.payer_user_id === me))
      .sort((a, z) => z.created_at.localeCompare(a.created_at)).map((c) => topupView(c, me)));
    if (method === "PUT" && what === "low-balance") {
      Object.assign(w, { low_threshold_minor: Number(b.threshold_minor), grace_days: Number(b.grace_days ?? 7) });
      w.low_since = bal(w.wallet_id) < w.low_threshold_minor ? new Date().toISOString() : null;
      return hit(walletView(w));
    }
    const rows = filtered(w.wallet_id, q);
    if (GET && what === "statement.csv") return hit(["date_utc,type,amount,currency,balance_after,note,transaction_id", ...[...rows].reverse().map((x) =>
      [x.created_at.slice(0, 19).replace("T", " "), x.kind, plainAmount(x.amount_minor, x.currency).replace("\u2212", "-").replace(/,/g, ""), x.currency,
        plainAmount(x.balance_after_minor, x.currency).replace("\u2212", "-").replace(/,/g, ""), `"${x.memo.replace(/"/g, "\"\"")}"`, x.transaction_id].join(","))].join("\r\n"));
    if (GET && what === "statement") {
      const from = q.cursor ? rows.findIndex((x) => x.entry_id === q.cursor) + 1 : 0, size = Number(q.limit ?? 50), page = rows.slice(from, from + size);
      return hit({ wallet: walletView(w), entries: page, next_cursor: from + size < rows.length ? page[page.length - 1]!.entry_id : null, count: rows.length,
        in_minor: rows.reduce((a, x) => a + Math.max(x.amount_minor, 0), 0), out_minor: rows.reduce((a, x) => a + Math.max(-x.amount_minor, 0), 0) });
    }
  }
  if ((m = at(/^\/checkouts\/([^/]+)(?:\/(check|cancel|simulate))?$/))) {
    const c = checkouts.find((x) => x.checkout_id === m![1]);
    if (!c || c.payer_user_id !== me) return no(404, "checkout not found");
    if (m[2] === "cancel" && c.status !== "pending") return no(409, "this payment is no longer open");
    if (m[2] === "cancel" || (m[2] === "simulate" && b.outcome === "expired")) Object.assign(c, { status: "expired", url: "" });
    if (m[2] === "simulate" && b.outcome === "paid") settle(c);
    const w = walletOf(c.wallet_id)!;
    return hit({ ...topupView(c, me), owner_kind: w.owner_kind, group_id: w.owner_kind === "group" ? w.owner_id : null, mode: now.mode, purpose: purposeOf(w) });
  }
  if ((m = at(/^\/plans\/([^/]+)$/))) {
    const pl = plans.find((x) => x.plan_id === m![1]);
    if (!pl || GROUPS[pl.group_id]!.admin !== me) return no(404, "plan not found");
    if (pl.status === "cancelled" && method === "PATCH") return no(409, "this plan was cancelled: set up a new one");
    if (method === "DELETE") {
      pl.status = "cancelled";
      for (const s of shares) if (s.plan_id === pl.plan_id && s.status === "open") s.status = "cancelled";
      return hit({ status: "deactivated" });
    }
    const next = { ...planView(pl), ...b } as PlanIn;
    const bad = b.active === false ? null : planProblem(next, GROUPS[pl.group_id]!.members);
    if (bad) return no(400, bad);
    if ("active" in b) pl.status = b.active ? "active" : "paused";
    for (const k of ["name", "mode", "monthly_amount_minor"] as const) if (b[k] !== undefined && b[k] !== null) Object.assign(pl, { [k]: b[k] });
    if (b.payer_user_id) pl.payer_user_id = String(b.payer_user_id);
    if (b.shares_bps) pl.shares_bps = b.shares_bps as Record<string, number>;
    return hit(planView(pl));
  }
  if ((m = at(/^\/contributions\/([^/]+)\/([a-z-]+)$/))) {
    const s = shares.find((x) => x.contribution_id === m![1]), what = m[2]!;
    if (!s) return no(404, "contribution not found");
    if (s.status !== "open") return no(400, "contribution is already settled");
    const paid = { status: "paid", paid_by: me, paid_at: new Date().toISOString(), pool_requested: false };
    if (what === "checkout") {
      if (closed) return closed;
      const again = checkouts.find((c) => c.contribution_id === s.contribution_id && c.payer_user_id === me && c.status === "pending");
      return hit({ ...topupView(again ?? checkout(walletOf(s.wallet_id)!, me, Math.max(s.amount_minor, 50), { contribution_id: s.contribution_id, method: b.method === "crypto" ? "crypto" : "card" }), me), notice: NOTICE });
    }
    if (what === "pay-from-wallet") {
      const w = wallet("user", me, s.currency);
      if (bal(w.wallet_id) < s.amount_minor) return no(400, "your wallet does not hold enough for this share");
      post(w, "transfer", -s.amount_minor, `Share of ${s.plan_name}`); post(walletOf(s.wallet_id)!, "transfer", s.amount_minor, `Share of ${s.plan_name}`);
      return hit(Object.assign(s, paid));
    }
    if (GROUPS[s.group_id]!.admin !== me) return no(403, "group admins only");
    if (what === "waive") return hit(Object.assign(s, { status: "waived", pool_requested: false }));
    if (what === "cover-from-pool") return hit(Object.assign(s, { pool_requested: true }));
  }
  return { hit: false };
}

function staff(method: string, p: string, b: Obj): Res {
  if (method === "GET" && p === "/admin/ledger-check") return hit({ ok: true, problems: { unbalanced_transactions: [], stray_entries: [], checkouts_off: [] }, currency_totals: { USD: 0, CAD: 0 },
    notes: { below_zero: [], deleted_account_with_money: [], archived_group_with_money: [{ wallet_id: "w_old", owner_kind: "group", currency: "CAD", balance_minor: 1200 }] } });
  if (method === "GET" && p === "/admin/pool-requests") return hit(shares.filter((s) => s.pool_requested && s.status === "open").map((s) => ({ ...s, group_name: GROUPS[s.group_id]!.name, requested_by: GROUPS[s.group_id]!.admin, requested_at: ago(0.2), pool_balance_minor: bal(wallet("pool", "shared", s.currency).wallet_id) })));
  const s = shares.find((x) => x.contribution_id === /^\/admin\/pool-requests\/([^/]+)\/decide$/.exec(p)?.[1]);
  if (method !== "POST" || !s) return no(404, "contribution not found");
  const pool = wallet("pool", "shared", s.currency);
  if (b.approve && bal(pool.wallet_id) < s.amount_minor) return no(400, "the pay-it-forward pool cannot cover this share right now");
  if (b.approve) { post(pool, "transfer", -s.amount_minor, "Share covered"); post(walletOf(s.wallet_id)!, "transfer", s.amount_minor, `Share of ${s.plan_name}`); Object.assign(s, { status: "paid", paid_by: "pool", paid_at: new Date().toISOString() }); }
  s.pool_requested = false;
  return hit(s);
}

function group(method: string, id: string, p: string, b: Obj, me: string, q: Obj): Res {
  const g = GROUPS[id];
  if (!g || !g.members.includes(me)) return no(404, "group not found");
  const admin = g.admin === me;
  if (method === "GET" && p === "/wallet") return hit(walletView(wallet("group", id, String(q.currency ?? "USD"))));
  if (method === "GET" && p === "/wallets") {
    wallet("group", id);
    const all = wallets.filter((w) => w.owner_kind === "group" && w.owner_id === id).map(walletView);
    return hit({ group_id: id, group_name: g.name, archived: false, can_manage: admin, changes_need_vote: g.vote, wallets: all.sort((a, z) => Number(a.balance_minor === 0) - Number(z.balance_minor === 0)) });
  }
  if (method === "GET" && p === "/contributions") return hit([...shares].filter((s) => s.group_id === id).sort((a, z) => z.period.localeCompare(a.period)));
  if (method === "GET" && p === "/plans") return hit(plans.filter((x) => x.group_id === id).map(planView));
  if (method === "POST" && p === "/plans/preview") {
    const x = b as unknown as PlanIn, bad = planProblem(x, g.members);
    if (bad) return no(400, bad);
    const amounts = parts({ mode: x.mode, monthly_amount_minor: x.monthly_amount_minor, payer_user_id: x.payer_user_id ?? null, shares_bps: x.shares_bps ?? {} }, g.members);
    return hit({ amounts, total_minor: x.monthly_amount_minor, currency: x.currency, next_charge_date: new Date().toISOString().slice(0, 10), min_payment_minor: 50,
      below_minimum: Object.keys(amounts).filter((u) => amounts[u]! < 50), needs_vote: g.vote });
  }
  if (!admin) return no(403, "group admins only");
  if (method === "POST" && p === "/contributions/open") return hit({ opened: plans.filter((x) => x.group_id === id && x.status === "active").reduce((a, x) => a + openPlan(x, month()), 0), period: month() });
  if (method === "POST" && p === "/plans") {
    const x = b as unknown as PlanIn, bad = planProblem(x, g.members);
    if (bad) return no(400, bad);
    if (g.vote) return hit({ status: "proposed", proposal_id: `pr_${++n}` });
    const pl: P = { plan_id: `pl_${++n}`, group_id: id, wallet_id: wallet("group", id, x.currency).wallet_id, name: x.name || "Monthly contribution", mode: x.mode, monthly_amount_minor: x.monthly_amount_minor,
      payer_user_id: x.payer_user_id ?? null, shares_bps: x.shares_bps ?? {}, status: "active", created_at: new Date().toISOString() };
    plans.unshift(pl);
    return hit(planView(pl));
  }
  return { hit: false };
}
