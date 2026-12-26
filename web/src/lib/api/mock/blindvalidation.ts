/** In-memory mock of /v1/blindvalidation (services/agora/modules/blindvalidation): the same states, turns and actions.
 * Seeds a study waiting for the member, an invitation to the member's lab, an opened one and a published record. */
import type { PublicStudy, Study, StudyAction, StudyRole } from "../blindvalidation";
import { b64d, b64e, sha256Hex } from "@/lib/vault/crypto";

type Res = { hit: boolean; out?: unknown; status?: number; error?: string };
type Row = Study & { prediction_b64: string | null; protocol_b64: string | null; result_b64: string | null };
const ok = (out: unknown): Res => ({ hit: true, out });
const err = (status: number, error: string): Res => ({ hit: true, status, error });
const DAY = 86_400_000;
const inDays = (d: number) => new Date(Date.now() + d * DAY).toISOString();
const text = (t: string) => b64e(new TextEncoder().encode(JSON.stringify({ v: 1, text: t, file: null, salt: "bW9jaw==", pad: "" })));
const PAY = "The lab is paid when it submits a valid result that follows the agreed protocol, never on whether the prediction was right.";
const UNPAID = "This study is unpaid: no money changes hands.";
const PUBLISH = "The outcome is published whatever it is. Neither side can stop it; either side can add its own reading of the outcome.";
const NAMES: Record<string, string> = { u_ada: "Ada Okafor", u_lin: "Lin Haoran", u_sofia: "Sofía Ramírez", u_kwame: "Kwame Mensah" };
const LABS = [{ user_id: "u_kwame", display_name: "Kwame Mensah", fields: ["Climate science"], methods: ["Field sampling", "Remote sensing"] },
  { user_id: "u_sofia", display_name: "Sofía Ramírez", fields: ["Cell biology"], methods: ["Single-cell sequencing"] }];

let rows: Row[] = [];
let n = 0;
/** The hash of the protocol's real bytes, as the API gives it (the screen checks it before the lab agrees). */
function hashProtocol(s: Row): void {
  if (s.protocol_b64) void sha256Hex(b64d(s.protocol_b64)).then((h) => { s.protocol_sha256 = h; });
}
const PROTOCOL = "Grow 40 seedlings per group under the same light. Water group A as usual, group B with half the water. After 21 days weigh the dry roots. Exclude plants with visible disease. Report the mean and spread for each group.";

function study(over: Partial<Row>): Row {
  return { id: `bv_${++n}`, title: "", field: "", state: "draft", team_id: "u_ada", lab_id: null, team_name: null, lab_name: null, price_minor: 0,
    currency: "USD", deal_id: null, funded_at: null, payment_state: null, custody: "agora", prediction_sealed_at: null, protocol_sha256: null,
    protocol_version: 0, change_request: null, result_deadline: null, result_at: null, invite_expires_at: null, open_by: null, opened_at: null,
    prediction_withheld: false, readings: {}, publish_consent: {}, publish_at: null, published: false, published_at: null, ended_at: null,
    ended_note: null, created_at: inDays(-1), your_role: "team", waiting_on: null, actions: [], payment_rule: "", publish_rule: PUBLISH,
    prediction_b64: null, protocol_b64: null, result_b64: null, ...over };
}
export function resetBlindValidation(): void {
  n = 0;
  rows = [
    study({ title: "Does half the water change root weight in barley?", field: "Plant biology", state: "protocol_sealed", team_id: "u_kwame", lab_id: "u_ada",
      prediction_sealed_at: inDays(-6), protocol_b64: text(PROTOCOL), protocol_version: 1, protocol_sha256: "a".repeat(64), created_at: inDays(-8) }),
    study({ title: "Bloom timing in a warmer lake", field: "Ecology", state: "prediction_sealed", prediction_sealed_at: inDays(-2),
      prediction_b64: text("Blooms start 7 to 11 days earlier."), created_at: inDays(-3) }),
    study({ title: "Enzyme activity after freezing", field: "Biochemistry", state: "opened", lab_id: "u_sofia", prediction_sealed_at: inDays(-40),
      protocol_b64: text("Measure activity before and after 30 days at -20 °C, three batches."), protocol_version: 1, protocol_sha256: "b".repeat(64),
      prediction_b64: text("At least 90% of the activity is left after 30 days."), result_b64: text("Mean activity left: 71% (three batches: 68%, 72%, 73%)."),
      result_at: inDays(-2), opened_at: inDays(-2), publish_at: inDays(12), created_at: inDays(-45),
      readings: { lab: { reading: "did_not_hold", note: "Clear loss in every batch." } }, publish_consent: { lab: true } }),
    study({ title: "Memory for word pairs after a nap", field: "Psychology", state: "opened", team_id: "u_lin", lab_id: "u_kwame", prediction_sealed_at: inDays(-90),
      protocol_b64: text("60 people, two groups, 40 word pairs, test after 4 hours."), protocol_sha256: "c".repeat(64), protocol_version: 1,
      prediction_b64: text("The nap group remembers at least 5 more pairs."), result_b64: text("Difference: 6.1 pairs (nap 27.4, no nap 21.3)."),
      result_at: inDays(-20), opened_at: inDays(-20), published: true, published_at: inDays(-12), created_at: inDays(-95),
      readings: { team: { reading: "held" }, lab: { reading: "held", note: "A larger sample would help." } } }),
  ];
  rows.forEach(hashProtocol);
}
resetBlindValidation();

const ready = (s: Row) => !s.price_minor || !!s.funded_at;
function turn(s: Row): StudyRole | null {
  if (["draft", "prediction_sealed", "lab_accepted", "result_in"].includes(s.state)) return "team";
  if (["lab_invited", "protocol_sealed"].includes(s.state)) return "lab";
  return s.state === "protocol_agreed" ? (ready(s) ? "lab" : "team") : null;
}
function actions(s: Row, role: StudyRole): StudyAction[] {
  if (s.state === "opened") {
    const out: StudyAction[] = ["add_reading"];
    if (!s.published && !s.publish_consent[role]) out.push("publish");
    return out;
  }
  const team: Partial<Record<Study["state"], StudyAction[]>> = {
    draft: ["seal_prediction", "set_deadline", "cancel"], prediction_sealed: ["invite_lab", "set_deadline", "cancel", "seal_prediction"],
    lab_invited: ["withdraw_invitation", "set_deadline", "cancel"], lab_accepted: ["send_protocol", "set_deadline", "cancel"],
    protocol_sealed: ["send_protocol", "set_deadline", "cancel"], protocol_agreed: ready(s) ? (s.price_minor ? [] : ["set_deadline"]) : ["fund", "cancel"],
    result_in: ["open_prediction"] };
  const lab: Partial<Record<Study["state"], StudyAction[]>> = {
    lab_invited: ["accept", "decline"], lab_accepted: ["withdraw"], protocol_sealed: ["agree_protocol", "request_changes", "withdraw"],
    protocol_agreed: ready(s) ? ["submit_result", "withdraw"] : ["withdraw"] };
  return (role === "team" ? team : lab)[s.state] ?? [];
}
function view(s: Row, me: string): Study {
  const { prediction_b64: _p, protocol_b64: _q, result_b64: _r, ...d } = s;
  void _p; void _q; void _r;
  const role: StudyRole = s.team_id === me ? "team" : "lab";
  return { ...d, your_role: role, waiting_on: turn(s), actions: actions(s, role), team_name: NAMES[s.team_id] ?? null, lab_name: s.lab_id ? NAMES[s.lab_id] ?? null : null,
    payment_rule: s.price_minor ? PAY : UNPAID };
}
const pub = (s: Row): PublicStudy => ({ id: s.id, title: s.title, field: s.field, published: true, published_at: s.published_at!, opened_at: s.opened_at,
  prediction_sealed_at: s.prediction_sealed_at, team_name: NAMES[s.team_id] ?? null, lab_name: NAMES[s.lab_id ?? ""] ?? null, paid: !!s.price_minor,
  prediction_withheld: s.prediction_withheld, readings: s.readings, protocol_sha256: s.protocol_sha256 });
const now = () => new Date().toISOString();
function openBoth(s: Row): void { Object.assign(s, { state: "opened", opened_at: now(), publish_at: inDays(14), open_by: null }); }

export function blindValidationMock(method: string, path: string, body: unknown, me: string, query: Record<string, unknown>): Res {
  if (!path.startsWith("/blindvalidation/")) return { hit: false };
  const b = (body ?? {}) as Record<string, string & number>;
  const [, , kind, id, ...rest] = path.split("/").map(decodeURIComponent);
  const act = rest.join("/");
  if (kind === "options") return ok({ paid_available: false, currencies: ["USD", "EUR", "GBP"], payment_rule: PAY, unpaid_rule: UNPAID, publish_rule: PUBLISH,
    invite_days: 14, open_days: 7, publish_days: 14, default_result_days: 60, max_result_days: 730 });
  if (kind === "public") {
    const done = rows.filter((s) => s.published);
    if (!id) return ok({ items: done.map(pub), next_before: null });
    const s = done.find((x) => x.id === id);
    return s ? ok({ ...pub(s), protocol_b64: s.protocol_b64, prediction_b64: s.prediction_b64, result_b64: s.result_b64 }) : err(404, "not published");
  }
  if (kind !== "studies") return { hit: false };
  if (!id) {
    if (method === "POST") {
      const s = study({ title: b.title, field: b.field, price_minor: b.price_minor, currency: b.currency, result_deadline: b.result_deadline ?? null, team_id: me, created_at: now() });
      rows.unshift(s);
      return ok(view(s, me));
    }
    const rank = (d: Study) => (d.waiting_on === d.your_role ? 0 : ["cancelled", "withdrawn", "expired"].includes(d.state) || d.published ? 2 : 1);
    return ok(rows.filter((s) => s.team_id === me || s.lab_id === me).map((s) => view(s, me)).sort((x, y) => rank(x) - rank(y)));
  }
  const s = rows.find((x) => x.id === id && (x.team_id === me || x.lab_id === me));
  if (!s) return err(404, "study not found");
  const set = (o: Partial<Row>) => { Object.assign(s, o); return ok(view(s, me)); };
  if (method === "GET") {
    if (act === "") return ok(view(s, me));
    if (act === "lab-candidates") {
      const q = String(query.q ?? "").toLowerCase();
      return ok({ people: LABS.filter((p) => JSON.stringify(p).toLowerCase().includes(q)), left_out: true });
    }
    if (act === "protocol") return s.protocol_b64 ? ok({ protocol_b64: s.protocol_b64 }) : err(404, "no protocol yet");
    if (act === "opened") return s.state === "opened" ? ok({ prediction_b64: s.prediction_b64, prediction_withheld: s.prediction_withheld, result_b64: s.result_b64 })
      : err(409, "nothing opens until both the prediction and the result are in");
  }
  const role: StudyRole = s.team_id === me ? "team" : "lab";
  const freeLab = { lab_id: null, state: "prediction_sealed" as const, invite_expires_at: null, protocol_b64: null, protocol_sha256: null };
  switch (act) {
    case "prediction": return set({ state: "prediction_sealed", prediction_b64: b.custody === "team" ? null : b.payload_b64, custody: b.custody as unknown as Study["custody"], prediction_sealed_at: now() });
    case "lab": return set({ state: "lab_invited", lab_id: b.lab_id, invite_expires_at: inDays(14) });
    case "lab/accept": return set({ state: "lab_accepted", invite_expires_at: null });
    case "lab/withdraw-invitation": return set(freeLab);
    case "lab/decline": case "lab/withdraw": Object.assign(s, freeLab); return ok({ id, left: true });
    case "cancel": return set({ state: "cancelled", ended_at: now() });
    case "deadline": return set({ result_deadline: b.result_deadline });
    case "protocol":
      set({ state: "protocol_sealed", protocol_b64: b.payload_b64, protocol_version: s.protocol_version + 1, change_request: null });
      hashProtocol(s);
      return ok(view(s, me));
    case "protocol/agree": return b.protocol_sha256 !== s.protocol_sha256 ? err(409, "the team sent a newer protocol; read it before you agree")
      : set({ state: "protocol_agreed", result_deadline: s.result_deadline ?? inDays(60) });
    case "protocol/request-changes": return set({ state: "lab_accepted", change_request: b.note });
    case "result":
      if (s.custody === "team") return set({ state: "result_in", result_at: now(), result_b64: b.payload_b64, open_by: inDays(7) });
      openBoth(s);
      return set({ result_at: now(), result_b64: b.payload_b64 });
    case "open": openBoth(s); return set({ prediction_b64: text("Sample prediction (mock mode does not decrypt).") });
    case "reading": return set({ readings: { ...s.readings, [role]: { reading: b.reading as unknown as "held", note: b.note } } });
    case "publish": {
      const consent = { ...s.publish_consent, [role]: true };
      return set({ publish_consent: consent, ...(consent.team && consent.lab ? { published: true, published_at: now(), publish_at: null } : {}) });
    }
  }
  return { hit: false };
}
