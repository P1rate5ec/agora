/** In-memory mock of the Look, Then Pay routes (shapes match the backend). The other side of every purchase moves by
 * itself a moment after you do, so both roles can be walked with one member. No money moves. */
import { describeClaim } from "@/components/lookthenpay/claims";
import type { Claim, ClaimCatalogue, Listing, Purchase } from "../lookthenpay";

type Res = { hit: boolean; out?: unknown; status?: number; error?: string };
const err = (status: number, error: string): Res => ({ hit: true, status, error });
const ok = (out: unknown): Res => ({ hit: true, out });
const DAY = 86_400_000;
const NOTICE = "Agora never holds the money (card: payment on acceptance at the processor). The file is kept encrypted and opened only to check it; "
  + "the check reports pass or fail per claim and nothing else. A passed check is not a warranty of rights or of anything the claims do not say.";
/** How long the pretend other side takes. */
export const PARTNER_MS = 1500;

/** The sample file behind the seeded listings (SHA-256 below), so a downloaded copy really opens and matches. */
export function sampleCsv(): string {
  const species = ["Calanus finmarchicus", "Oithona similis", "Acartia clausi", "Temora longicornis"];
  let s = "site,sampled_on,depth_m,species,count\n";
  for (let i = 0; i < 120; i++) s += `S${1 + (i % 6)},2026-0${1 + (i % 6)}-${String(1 + (i % 28)).padStart(2, "0")},${5 + (i % 8) * 5},${species[i % 4]},${(i * 37) % 211}\n`;
  return s;
}
export const SAMPLE_SHA = "f8a2c5050bffa7305ed64e7c52194a30579989fefae190d2e80db4c7777dd719";
const KEY = new Uint8Array(32).fill(7);

const CATALOGUE: ClaimCatalogue = {
  claims: [
    { kind: "row_count_at_least", label: "Has at least this many rows", params: ["min"] },
    { kind: "row_count_at_most", label: "Has at most this many rows", params: ["max"] },
    { kind: "columns_include", label: "Contains these columns", params: ["columns"] },
    { kind: "rows_complete", label: "Every row has every column", params: [] },
    { kind: "no_missing_values", label: "No missing values", params: ["columns?"] },
    { kind: "column_range", label: "A column's numbers stay in a range", params: ["column", "min?", "max?"] },
    { kind: "column_type", label: "A column holds one type of value", params: ["column", "type"] },
    { kind: "allowed_values", label: "A column holds only these values", params: ["column", "values"] },
    { kind: "unique_values", label: "No repeats in a column", params: ["column"] },
    { kind: "no_formulas", label: "No spreadsheet formulas in the cells", params: [] },
    { kind: "format_is", label: "Is this type of file", params: ["format"] },
    { kind: "sha256_equals", label: "Is exactly the file with this checksum", params: ["sha256"] },
    { kind: "metric_at_least", label: "A reported result is at least this high", params: ["metric", "min"] },
    { kind: "metric_at_most", label: "A reported result is at most this high", params: ["metric", "max"] },
  ],
  formats: [["csv", "CSV table"], ["tsv", "TSV table"], ["json", "JSON"], ["jsonl", "JSON Lines"], ["parquet", "Parquet"], ["zip", "ZIP archive"], ["pdf", "PDF"]]
    .map(([value, label]) => ({ value: value!, label: label! })),
  types: [{ value: "number", label: "a number" }, { value: "integer", label: "a whole number" }, { value: "date", label: "a date (YYYY-MM-DD)" }],
  max_claims: 20, kinds: ["dataset", "model", "code", "document", "other"], currencies: ["USD", "EUR", "GBP", "CAD"], max_price_minor: 1_000_000, notice: NOTICE,
};

type L = Listing & { seller_id: string };
type P = Purchase & { movesAt?: number; bytes?: number };
interface State { listings: L[]; purchases: P[]; n: number }
const iso = (ms: number) => new Date(ms).toISOString();

const CLAIMS: Claim[] = [
  { id: "a1", kind: "row_count_at_least", params: { min: 120 } },
  { id: "a2", kind: "columns_include", params: { columns: ["site", "sampled_on", "depth_m", "species", "count"] } },
  { id: "a3", kind: "column_range", params: { column: "depth_m", min: 0, max: 60 } },
  { id: "a4", kind: "no_missing_values", params: {} },
];

function seed(): State {
  const now = Date.now();
  const listing = (id: string, seller_id: string, title: string, description: string, price_minor: number, currency: string, claims = CLAIMS, kind = "dataset", age = 2): L => ({
    id, seller_id, title, descriptor: { description, kind, licence: "Use in your own research and publications. Do not pass the file on.", file_name: "samples.csv", file_size: 4611 },
    assertions: claims, artifact_sha256: SAMPLE_SHA, price_minor, currency, state: "listed", revision: 1, created_at: iso(now - age * DAY) });
  const listings = [
    listing("ltpl_1", "u_sofia", "Copepod counts, six coastal sites, 2026", "Depth-resolved counts of four copepod species from monthly net hauls. One row per haul and species.", 24_000, "EUR"),
    listing("ltpl_2", "u_kwame", "Hourly storm-surge levels, 14 gauges", "Quality-controlled sea levels with gauge metadata. Gaps are marked, not filled.", 9_900, "USD", CLAIMS.slice(0, 2), "dataset", 9),
    listing("ltpl_3", "u_lin", "Trained classifier for Turing patterns", "Weights and a results file with held-out accuracy.", 65_000, "USD", [{ id: "a1", kind: "metric_at_least", params: { metric: "accuracy", min: 0.91 } }], "model", 20),
    listing("ltpl_4", "u_ada", "Plankton net samples, North Sea", "Site, date, depth, species and count for 120 hauls.", 18_000, "EUR", CLAIMS, "dataset", 5),
  ];
  const p = (id: string, l: L, buyer_id: string, over: Partial<P>): P => ({ ...newPurchase(id, l, buyer_id, now - DAY), ...over });
  return { n: 10, listings, purchases: [
    p("ltpp_1", listings[1]!, "u_ada", { state: "deposited", money: "waiting", deal_id: "deal_ltp1", package: { sha256: SAMPLE_SHA, size: 4639, available: true },
      history: [{ at: iso(now - DAY), step: "requested" }, { at: iso(now - 5 * 3_600_000), step: "deposited" }] }),
    p("ltpp_2", listings[3]!, "u_lin", {}),
    p("ltpp_3", listings[2]!, "u_ada", { state: "refunded", money: "refunded", deal_id: "deal_ltp3", results: { a1: false },
      history: [{ at: iso(now - 15 * DAY), step: "requested" }, { at: iso(now - 14 * DAY), step: "deposited" }, { at: iso(now - 13 * DAY), step: "funded" }, { at: iso(now - 13 * DAY + 60_000), step: "check_failed" }, { at: iso(now - 13 * DAY + 61_000), step: "refunded" }] }),
  ] };
}
function newPurchase(id: string, l: L, buyer_id: string, at = Date.now()): P {
  return { id, listing_id: l.id, buyer_id, seller_id: l.seller_id, role: "buyer", state: "awaiting_deposit", deal_id: null, results: {}, title: l.title, descriptor: l.descriptor,
    assertions: l.assertions, artifact_sha256: l.artifact_sha256, price_minor: l.price_minor, currency: l.currency, money: "none", turn: "seller", next: "wait_for_file", can_stop: true,
    package: { sha256: null, size: null, available: false }, history: [{ at: iso(at), step: "requested" }], expires_at: iso(at + 14 * DAY), created_at: iso(at) };
}
let st: State | null = null;
const state = () => (st ??= seed());
export function resetLookThenPay(): void { st = null; }
/** Tests: let the other side of every purchase move now. */
export function mockPartnerMoves(): void { for (const p of state().purchases) if (p.movesAt) p.movesAt = 1; }

const step = (p: P, name: string) => { p.history = [...p.history, { at: iso(Date.now()), step: name }]; p.expires_at = iso(Date.now() + 14 * DAY); };
function deposited(p: P) {
  Object.assign(p, { state: "deposited", money: "waiting", deal_id: `deal_${p.id}`, package: { sha256: p.artifact_sha256, size: p.bytes ?? 4639, available: true }, movesAt: undefined });
  step(p, "deposited");
}
function paid(p: P) { p.money = "held"; p.movesAt = undefined; step(p, "funded"); }

function view(p: P, me: string) {
  const role = p.seller_id === me ? "seller" : "buyer";
  if (p.movesAt && Date.now() >= p.movesAt) { if (p.state === "awaiting_deposit" && role === "buyer") deposited(p); else if (p.state === "deposited" && role === "seller") paid(p); }
  const next = p.state === "awaiting_deposit" ? (role === "seller" ? "hand_over" : "wait_for_file")
    : p.state === "deposited" ? (p.money === "held" ? "check" : role === "buyer" ? "pay" : "wait_for_payment")
      : p.state === "exchange_failed" ? "retry" : p.state === "exchanged" && role === "buyer" ? "download" : "done";
  const { movesAt: _m, bytes: _b, ...rest } = p;
  return { ...rest, role, next, can_stop: ["awaiting_deposit", "deposited", "exchange_failed"].includes(p.state), notice: NOTICE,
    assertions: p.assertions.map((a) => ({ ...a, text: describeClaim(a) })),
    ...(role === "seller" && p.state === "awaiting_deposit" ? { upload: { key_received: false, received: 0, max_bytes: 200 * 1024 * 1024, chunk_bytes: 1_000_000 } } : {}) };
}
const listingOut = (l: L, me: string) => ({ ...l, mine: l.seller_id === me, notice: NOTICE, assertions: l.assertions.map((a) => ({ ...a, text: describeClaim(a) })),
  my_purchase_id: state().purchases.find((p) => p.listing_id === l.id && p.buyer_id === me && ["awaiting_deposit", "deposited", "exchange_failed"].includes(p.state))?.id ?? null });

export async function mockPackage(id: string): Promise<Blob> {
  const p = state().purchases.find((x) => x.id === id);
  if (p?.state !== "exchanged") throw new Error("Could not download the file. Try again.");
  const iv = new Uint8Array(12).fill(1);
  const key = await crypto.subtle.importKey("raw", KEY, { name: "AES-GCM" }, false, ["encrypt"]);
  const ct = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv }, key, new TextEncoder().encode(sampleCsv())));
  return new Blob([iv, ct]);
}

export function lookThenPayMock(method: string, fullPath: string, body: unknown, me: string, query: Record<string, unknown> = {}): Res {
  if (!fullPath.startsWith("/lookthenpay/")) return { hit: false };
  const path = fullPath.split("?")[0]!.slice("/lookthenpay".length);
  const s = state();
  const b = (body ?? {}) as Record<string, unknown>;
  if (path === "/claims") return ok(CATALOGUE);
  if (path === "/listings" && method === "GET") {
    const words = String(query.q ?? "").toLowerCase().split(/\s+/).filter(Boolean);
    let rows = s.listings.filter((l) => (query.mine ? l.seller_id === me : l.state === "listed"));
    if (query.kind) rows = rows.filter((l) => l.descriptor.kind === query.kind);
    rows = rows.filter((l) => words.every((w) => `${l.title} ${l.descriptor.description ?? ""}`.toLowerCase().includes(w)));
    if (query.sort === "price_low" || query.sort === "price_high") rows = [...rows].sort((x, y) => (query.sort === "price_low" ? 1 : -1) * (x.price_minor - y.price_minor));
    else rows = [...rows].sort((x, y) => String(y.created_at).localeCompare(String(x.created_at)));
    return ok({ items: rows.map((l) => listingOut(l, me)), next_cursor: null, notice: NOTICE });
  }
  if (path === "/listings" && method === "POST") {
    const l = { ...(b as unknown as L), id: `ltpl_${++s.n}`, seller_id: me, state: "listed" as const, revision: 1, created_at: iso(Date.now()) };
    s.listings.unshift(l);
    return ok(listingOut(l, me));
  }
  let m = /^\/listings\/([^/]+)(?:\/(withdraw|relist|report|purchase))?$/.exec(path);
  if (m) {
    const l = s.listings.find((x) => x.id === m![1]);
    if (!l || (l.state !== "listed" && l.seller_id !== me)) return err(404, "listing not found");
    const mine = l.seller_id === me;
    if (method === "GET") return ok(listingOut(l, me));
    if (m[2] === "report") return ok({ report_id: "rep_ltp" });
    if (m[2] === "purchase") {
      if (mine) return err(400, "you cannot buy your own listing");
      if (b.revision !== undefined && b.revision !== l.revision) return err(409, "the seller has changed this listing since you opened it; look at it again first");
      const open = listingOut(l, me).my_purchase_id;
      let p = s.purchases.find((x) => x.id === open);
      if (!p) { p = { ...newPurchase(`ltpp_${++s.n}`, l, me), movesAt: Date.now() + PARTNER_MS }; s.purchases.unshift(p); }
      return ok(view(p, me));
    }
    if (!mine) return err(404, "listing not found");
    if (method === "PATCH") { Object.assign(l, b, { revision: l.revision + 1 }); return ok(listingOut(l, me)); }
    if (method === "DELETE") {
      if (s.purchases.some((p) => p.listing_id === l.id)) return err(409, "someone has already asked to buy this, so its record stays; withdraw the listing instead");
      s.listings = s.listings.filter((x) => x !== l);
      return ok({ deleted: true });
    }
    if (m[2] === "withdraw") {
      l.state = "withdrawn";
      for (const p of s.purchases) if (p.listing_id === l.id && p.state === "awaiting_deposit") { p.state = "cancelled"; step(p, "cancelled"); }
      return ok(listingOut(l, me));
    }
    if (m[2] === "relist") { l.state = "listed"; return ok(listingOut(l, me)); }
    return { hit: false };
  }
  if (path === "/purchases" && method === "GET") {
    const rows = s.purchases.filter((p) => (query.role === "buyer" ? p.buyer_id === me : query.role === "seller" ? p.seller_id === me : p.buyer_id === me || p.seller_id === me)
      && (!query.listing_id || p.listing_id === query.listing_id));
    return ok({ items: rows.map((p) => view(p, me)), next_cursor: null });
  }
  m = /^\/purchases\/([^/]+)(?:\/(deposit|file|file\/finish|fund|check|abandon|key|received))?$/.exec(path);
  const p = m ? s.purchases.find((x) => x.id === m![1]) : undefined;
  if (!m) return { hit: false };
  if (!p || (p.buyer_id !== me && p.seller_id !== me)) return err(404, "purchase not found");
  if (method === "GET" && !m[2]) return ok(view(p, me));
  switch (m[2]) {
    case "deposit": p.bytes = 0; return ok(view(p, me));
    case "file": p.bytes = (p.bytes ?? 0) + Number(b.size ?? 0); return ok({ purchase_id: p.id, received: p.bytes });
    case "file/finish": deposited(p); p.movesAt = Date.now() + PARTNER_MS; return ok(view(p, me));
    case "fund": {
      if (p.buyer_id !== me) return err(403, "only the buyer pays");
      paid(p);  // the mock card partner confirms at once
      return ok({ deal_id: p.deal_id, state: "funded", checkout_url: null });
    }
    case "check":
      if (p.money !== "held") return err(409, "the buyer's payment must be confirmed before the check runs");
      p.results = Object.fromEntries(p.assertions.map((a) => [a.id, true]));
      step(p, "check_passed");
      p.state = "exchanged"; p.money = "paid_out"; step(p, "exchanged"); p.expires_at = iso(Date.now() + 30 * DAY);
      return ok(view(p, me));
    case "abandon": {
      const back = p.money === "held";
      p.state = back ? "refunded" : "cancelled"; p.money = back ? "refunded" : p.deal_id ? "stopped" : "none"; p.package = { ...p.package, available: false };
      step(p, back ? "refunded" : "cancelled");
      return ok(view(p, me));
    }
    case "key": return p.state === "exchanged" ? ok({ key_b64: btoa(String.fromCharCode(...KEY)) }) : err(404, "no key available");
    case "received": if (!p.history.some((h) => h.step === "downloaded")) step(p, "downloaded"); return ok(view(p, me));
    default: return { hit: false };
  }
}
