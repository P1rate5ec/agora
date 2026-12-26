/** In-memory mock of /v1/grantshelf with the module's rules: anonymous search, locked keys, terms first, loan states.
 * Stores what the client sends (ciphertext only). In a browser demo two applications are on the shelf and their lender
 * says yes to every request, so the whole loan can be walked through. */
import { fingerprint } from "@/lib/vault/fingerprint";
import { demoMode, mockVaultKey } from "./vault";

type Obj = Record<string, unknown>;
type Out = { hit: boolean; out?: unknown; status?: number; error?: string };
let apps: Obj[] = [];
let docs: Record<string, Obj> = {};
let loans: Obj[] = [];
let log: Obj[] = [];
/** Demo lender's entry keys, by `app/part`. */
let demoKeys: Record<string, Uint8Array<ArrayBuffer>> = {};
let seeded: Promise<void> | null = null;
let n = 0;
export function resetGrantshelf(): void {
  apps = []; docs = {}; loans = []; log = []; demoKeys = {}; seeded = null; n = 0;
}
const P = "/grantshelf";
const PARTS = ["full_text", "aims_page", "reviewer_summary"];
const now = () => new Date().toISOString();
const ok = (out: unknown): Out => ({ hit: true, out });
const err = (status: number, error: string): Out => ({ hit: true, status, error });
const INFO = {
  checklist: ["Remove or black out personal data: names of staff, students and referees you are not entitled to share, emails, phone numbers.",
    "Remove salaries, personal budget lines and any employment or immigration details.",
    "Remove confidential partner, industry or unpublished third-party data you do not own.",
    "Check the funder's terms: some funders treat applications and reviews as confidential. You are responsible for lending only what you may.",
    "Remove reviewer names or anything that identifies a reviewer.",
    "Do not lend text you do not want copied: borrowers agree not to reuse it, but a screenshot cannot be prevented."],
  terms: ["Use this application only to learn how a successful or unsuccessful application was written.", "Do not redistribute, copy, photograph or share it in any form.",
    "Do not reuse its text, figures or ideas in your own submissions.", "Access expires and can be revoked at any time; it is logged and watermarked with your loan id."],
  notice: "Agora does not provide legal advice. Whether you may lend a document depends on the funder's confidentiality terms and your institution's rules. View-only and the watermark discourage copying; they cannot prevent it.",
  max_content_bytes: 750_000,
};
const DEMO = [
  { funder: "NSERC", scheme: "Discovery Grant", year: 2024, field: "Oceanography", outcome: "funded", score_band: "top 15%", show_lender: "pen_name" },
  { funder: "ERC", scheme: "Starting Grant", year: 2023, field: "Ecology", outcome: "not_funded", score_band: "B, step 2", show_lender: "anonymous" },
];
async function seedDemo(): Promise<void> {
  const { encryptEntry, generateIdentity } = await import("@/lib/vault/crypto");
  const pub = (await generateIdentity()).publicKeyB64;
  for (const d of DEMO) {
    const id = `ga_demo${++n}`;
    apps.push({ ...d, id, lender_id: "demo_lender", audience: { scope: "everyone" }, status: "active" });
    const { body, key } = await encryptEntry("Aim 1. Show which physical change starts the spring bloom.\n\nWe will combine ten years of float profiles with a simple mixed-layer model. "
      + "The design separates light from mixing, which earlier studies could not do.\n\nAim 2. Turn the result into a forecast that fisheries can use.", pub);
    docs[`${id}/aims_page`] = { ...body };
    demoKeys[`${id}/aims_page`] = key;
  }
}
const offers = (a: Obj) => PARTS.filter((p) => docs[`${String(a.id)}/${p}`]);
const card = (a: Obj) => ({ id: a.id, funder: a.funder, scheme: a.scheme, year: a.year, field: a.field, outcome: a.outcome, score_band: a.score_band ?? null, offers: offers(a) });
const own = (a: Obj) => ({ ...card(a), audience: a.audience, show_lender: a.show_lender, status: a.status });
const seen = (a: Obj) => ({ ...card(a), lender: a.show_lender === "pen_name" ? { pen_name: "Quiet Heron", badges: ["PhD holder"] } : null });
const stateOf = (l: Obj) => (l.status !== "approved" ? l.status : Date.parse(String(l.expires_at)) <= Date.now() ? "expired" : "active");
function loanOut(l: Obj, lender: boolean): Obj {
  const a = apps.find((x) => x.id === l.application_id);
  const views = log.filter((x) => x.loan === l.id && x.action === "view");
  const d = { id: l.id, application: a ? (lender ? own(a) : seen(a)) : null, part: l.part, state: stateOf(l), message: l.message, terms_accepted: l.terms_accepted, requested_at: l.requested_at,
    expires_at: l.expires_at, thanked: l.thanked, watermark_id: l.watermark_id,
    key_changed: l.status === "approved" && fingerprint(mockVaultKey(String(l.borrower_id)) ?? "") !== l.fp };
  return lender ? { ...d, borrower: { pen_name: null, badges: [], fields: ["Marine biology"], career_stage: "postdoc" }, thanks_note: l.thanks_note, views: views.length, last_viewed_at: views.at(-1)?.at ?? null }
    : { ...d, terms: INFO.terms };
}
function end(match: (l: Obj) => boolean): void {
  for (const l of loans) if (match(l) && ["requested", "active"].includes(String(stateOf(l)))) Object.assign(l, { status: "revoked", wrapped_key: null });
}

export function grantshelfMock(method: string, path: string, body: unknown, me: string, query: Record<string, unknown> = {}): Out {
  if (!path.startsWith(`${P}/`)) return { hit: false };
  if (demoMode()) seeded ??= seedDemo();
  const b = (body ?? {}) as Obj;
  let m: RegExpExecArray | null;
  if (path === `${P}/redaction-checklist`) return ok(INFO);
  if (path === `${P}/search`) {
    const has = (k: string, v: unknown) => !query[k] || String(v).toLowerCase().includes(String(query[k]).toLowerCase());
    return ok(apps.filter((a) => a.lender_id !== me && a.status === "active" && offers(a).length && has("funder", a.funder) && has("scheme", a.scheme) && has("field", a.field)
      && (!query.year || a.year === Number(query.year))).map(seen));
  }
  if (path === `${P}/applications/mine`) return ok(apps.filter((a) => a.lender_id === me && a.status === "active").map(own).reverse());
  if (method === "POST" && path === `${P}/applications`) {
    const a = { ...b, id: `ga_${++n}`, lender_id: me, status: "active" };
    apps.push(a);
    return ok(own(a));
  }
  if ((m = /^\/grantshelf\/applications\/([^/]+)(?:\/(docs|loans)(?:\/([a-z_]+))?)?$/.exec(path))) {
    const a = apps.find((x) => x.id === m![1] && x.status === "active");
    const [, id, sub, part] = m;
    if (!a) return err(404, "application not found");
    if (sub === "loans") return ask(a, b, me);
    if (a.lender_id !== me) return err(404, "application not found");
    const k = `${id}/${part}`;
    if (sub === "docs" && method === "PUT") {
      if (!b.redaction_confirmed) return err(422, "confirm the redaction checklist before uploading");
      if (docs[k]) end((l) => l.application_id === id && l.part === part && l.status === "approved");
      docs[k] = b;
      return ok({ application_id: id, part, sha256: b.sha256, seal_id: "seal_g" });
    }
    if (sub === "docs" && method === "GET") {
      if (!docs[k]) return err(404, "document not found");
      const { ciphertext, ...rest } = docs[k];
      return ok({ part, ...rest, ...(String(query.content) === "false" ? {} : { ciphertext }) });
    }
    if (sub === "docs" && method === "DELETE") { delete docs[k]; end((l) => l.application_id === id && l.part === part); return ok({ ok: true }); }
    if (method === "PATCH") { Object.assign(a, b); return ok(own(a)); }
    if (method === "DELETE") { a.status = "withdrawn"; for (const p of PARTS) delete docs[`${id}/${p}`]; end((l) => l.application_id === id); return ok({ ok: true }); }
  }
  if (path === `${P}/loans/incoming`) return ok(loans.filter((l) => l.lender_id === me).map((l) => loanOut(l, true)).reverse());
  if (path === `${P}/loans/mine`) return ok(loans.filter((l) => l.borrower_id === me).map((l) => loanOut(l, false)).reverse());
  if ((m = /^\/grantshelf\/loans\/([^/]+)\/([a-z-]+)$/.exec(path))) return loanStep(m[1]!, m[2]!, b, me);
  return { hit: false };
}

function ask(a: Obj, b: Obj, me: string): Out {
  if (a.lender_id === me || !docs[`${String(a.id)}/${String(b.part)}`]) return err(404, "application not found");
  if (!mockVaultKey(me)) return err(409, "set up your vault key first: the lender's copy is locked to it");
  if (loans.some((l) => l.application_id === a.id && l.borrower_id === me && l.part === b.part && ["requested", "active"].includes(String(stateOf(l))))) return err(409, "you already have a request or loan for this");
  const l: Obj = { id: `gl_${++n}`, application_id: a.id, lender_id: a.lender_id, borrower_id: me, part: b.part, message: b.message ?? "", status: "requested", requested_at: now(), expires_at: null,
    terms_accepted: false, thanked: false, thanks_note: null, watermark_id: null, wrapped_key: null };
  loans.push(l);
  const key = demoKeys[`${String(a.id)}/${String(b.part)}`];
  if (key) void import("@/lib/vault/crypto").then(async ({ wrapKey }) => approve(l, await wrapKey(key, mockVaultKey(me)!), 72));
  return ok(loanOut(l, false));
}
function approve(l: Obj, wrapped_key: unknown, hours: number): void {
  Object.assign(l, { status: "approved", wrapped_key, fp: fingerprint(mockVaultKey(String(l.borrower_id))!), watermark_id: `gwm_${l.id as string}`, expires_at: new Date(Date.now() + hours * 3600_000).toISOString() });
}

function loanStep(id: string, step: string, b: Obj, me: string): Out {
  const l = loans.find((x) => x.id === id);
  const lenderStep = ["borrower-key", "approve", "decline", "revoke", "access-log"].includes(step);
  if (!l || (lenderStep ? l.lender_id : l.borrower_id) !== me) return err(404, "loan not found");
  const state = stateOf(l);
  if (step === "access-log") return ok(log.filter((x) => x.loan === id).map(({ action, at }) => ({ action, at })));
  if (["borrower-key", "approve", "decline"].includes(step)) {
    if (step === "approve" && state === "active" && JSON.stringify(l.wrapped_key) === JSON.stringify(b.wrapped_key)) return ok(loanOut(l, true)); // sent twice
    if (state !== "requested") return err(409, "request is not pending");
    const pub = mockVaultKey(String(l.borrower_id))!;
    if (step === "borrower-key") return ok({ public_key: pub, fingerprint: fingerprint(pub), changed_at: null, recently_changed: false });
    if (step === "decline") l.status = "declined";
    else {
      if (b.recipient_fingerprint !== fingerprint(pub)) return err(409, "the recipient's vault key changed after you loaded it");
      if (b.doc_sha256 !== docs[`${String(l.application_id)}/${String(l.part)}`]?.sha256) return err(409, "this part changed meanwhile; reload and approve again");
      approve(l, b.wrapped_key, Number(b.expires_in_hours ?? 72));
    }
    return ok(loanOut(l, true));
  }
  if (step === "revoke") {
    if (state !== "active") return err(409, "this loan is not running");
    Object.assign(l, { status: "revoked", wrapped_key: null });
    return ok(loanOut(l, true));
  }
  if (step === "return") {
    if (state !== "requested" && state !== "active") return err(409, "there is nothing to give back");
    Object.assign(l, { status: state === "requested" ? "cancelled" : "returned", wrapped_key: null });
  } else if (step === "accept-terms") {
    if (state !== "active") return err(409, "loan is not approved");
    l.terms_accepted = true;
  } else if (step === "content") {
    log.push({ loan: id, at: now(), action: state !== "active" ? `denied_${String(state)}` : l.terms_accepted ? "view" : "denied_terms" });
    if (state !== "active") return err(410, `loan is ${String(state)}`);
    if (!l.terms_accepted) return err(409, "accept the terms first");
    const { ciphertext, nonce, sha256, commit_alg, encrypted_meta } = docs[`${String(l.application_id)}/${String(l.part)}`]!;
    return ok({ loan_id: id, part: l.part, ciphertext, nonce, sha256, commit_alg, encrypted_meta, wrapped_key: l.wrapped_key, view_only: true, watermark_id: l.watermark_id, key_changed: false, expires_at: l.expires_at });
  } else if (step === "thanks") {
    if (l.thanked) return err(409, "you already said thanks");
    Object.assign(l, { thanked: true, thanks_note: b.text });
    return ok({ sent: true });
  } else return err(404, "loan not found");
  return ok(loanOut(l, false));
}
