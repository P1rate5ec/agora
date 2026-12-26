/** Mock of Score (services/agora/modules/score). Small in-memory state; resets with resetMock(). */
import type { ScoreInfo, ScoreProposal, ScoreSide } from "../score";

type Res = { hit: false } | { hit: true; out: unknown; status?: number; error?: string };
const ok = (out: unknown): Res => ({ hit: true, out });
const fail = (status: number, error: string): Res => ({ hit: true, out: null, status, error });
const day = (n: number) => new Date(Date.UTC(2026, 11, 20 + n, 9)).toISOString();
const SHA = "7f3a".repeat(16);

const INFO: ScoreInfo = {
  available: true, stand_in: true, entrypoint: "score.py", payments: false, max_fields: 12, max_decimals: 3, max_files: 50,
  max_sheets_per_pair: 5, max_attempts_per_pair: 10, max_file_bytes: 25 * 1024 * 1024,
  text: "This is a test server: nothing really runs and the numbers are made up. Do not use real models or data.",
};
const FIELDS = [{ name: "accuracy", min: 0, max: 1, decimals: 3 }, { name: "false_alarms", min: 0, max: 500, decimals: 0 }];

function base(id: string, over: Partial<ScoreProposal>): ScoreProposal {
  return {
    id, title: "Bleaching forecast on held-out reefs", status: "proposed", model_group_id: "g_reef", data_group_id: "g_bayes",
    model_group_name: "Reef Ecology Journal Club", data_group_name: "Bayesian Methods Reading Group", metrics: ["Share of reefs predicted right", "False alarms in 2025"], schema: { fields: FIELDS },
    max_bits: 19, visibility: "parties", approved_by_groups: ["g_reef"], ready: { model: false, data: false }, all_ready: false, my_files: [],
    sheet: null, sheet_sha256: null, signed_by_groups: [], seal_id: null, released_at: null, released: false, attempts: 0, price_minor: 0,
    currency: "EUR", deal_id: null, created_at: day(0), expires_at: day(14), proposed_by_me: false, asked_by_group: "g_reef", your_side: "data",
    can_act: true, waiting_for: ["data"], your_turn: true, erasing: false, ...over,
  };
}
const both = ["g_bayes", "g_reef"];
/** What the program printed. As on the server it is in no answer before both groups signed. */
const middle = (p: ScoreProposal) => (p.id === "sc_sign" ? { accuracy: 0.914, false_alarms: 12 } : Object.fromEntries(p.schema.fields.map((f) => [f.name, Number(((f.min + f.max) / 2).toFixed(f.decimals))])));
const seed = (): ScoreProposal[] => [
  base("sc_ask", {}),
  base("sc_files", { title: "Rainfall model, first test", status: "open", approved_by_groups: both, ready: { model: true, data: false } }),
  base("sc_sign", { title: "Coral cover model v2", status: "scored", approved_by_groups: both, ready: { model: true, data: true }, all_ready: true, sheet_sha256: SHA, signed_by_groups: ["g_reef"], attempts: 1 }),
  base("sc_done", { title: "Coral cover model v1", status: "released", approved_by_groups: both, ready: { model: true, data: true }, all_ready: true, sheet: { accuracy: 0.871, false_alarms: 31 }, sheet_sha256: SHA,
    signed_by_groups: both, released: true, released_at: day(2), seal_id: "seal_demo", visibility: "public", waiting_for: [], your_turn: false, expires_at: null, attempts: 1 }),
];
let rows = seed();
let n = 0;
export function resetScore(): void { rows = seed(); n = 0; }

const groupOf = (p: ScoreProposal, s: ScoreSide) => (s === "model" ? p.model_group_id : p.data_group_id);
function turn(p: ScoreProposal): ScoreProposal {
  const sides: ScoreSide[] = ["model", "data"];
  p.all_ready = p.ready.model && p.ready.data;
  p.released = p.status === "released" || (p.status === "wiped" && !!p.sheet);
  if (p.status === "proposed") p.waiting_for = sides.filter((s) => !p.approved_by_groups.includes(groupOf(p, s)));
  else if (p.status === "open") p.waiting_for = p.all_ready ? sides : sides.filter((s) => !p.ready[s]);
  else if (p.status === "scored") p.waiting_for = sides.filter((s) => !p.signed_by_groups.includes(groupOf(p, s)));
  else p.waiting_for = [];
  p.your_turn = p.can_act && !!p.your_side && p.waiting_for.includes(p.your_side);
  return p;
}

export function scoreMock(method: string, full: string, body: unknown): Res {
  if (!full.startsWith("/score/")) return { hit: false };
  const [path, qs] = full.split("?") as [string, string | undefined];
  const b = (body ?? {}) as Record<string, unknown>;
  if (path === "/score/info") return ok(INFO);
  const pub = /^\/score\/public\/([^/]+)$/.exec(path);
  if (pub) {
    const p = rows.find((x) => x.id === pub[1] && x.released && x.visibility === "public");
    return p ? ok({ id: p.id, title: p.title, metrics: p.metrics, schema: p.schema, sheet: p.sheet, sheet_sha256: p.sheet_sha256 }) : fail(404, "score sheet not found");
  }
  if (path === "/score/proposals" && method === "GET") return ok(rows);
  if (path === "/score/proposals" && method === "POST") {
    const mine: ScoreSide = b.model_group_id === "g_bayes" ? "model" : "data";
    const name = (id: unknown) => (id === "g_bayes" ? "Bayesian Methods Reading Group" : "Reef Ecology Journal Club");
    const p = turn(base(`sc_new${++n}`, {
      title: String(b.title), model_group_id: String(b.model_group_id), data_group_id: String(b.data_group_id), model_group_name: name(b.model_group_id), data_group_name: name(b.data_group_id),
      metrics: b.metrics as string[], schema: b.sheet_schema as ScoreProposal["schema"], visibility: b.visibility as "parties", your_side: mine, proposed_by_me: true, asked_by_group: "g_bayes", approved_by_groups: ["g_bayes"],
    }));
    rows.unshift(p);
    return ok(p);
  }
  const m = /^\/score\/proposals\/([^/]+)(\/[a-z]+)?$/.exec(path);
  const p = m && rows.find((x) => x.id === decodeURIComponent(m[1]!));
  if (!m || !p || !p.your_side) return fail(404, "score proposal not found");
  const step = m[2] ?? "";
  const mine = groupOf(p, p.your_side);
  if (method === "GET") return ok(p);
  if (step === "/approve" && p.status === "proposed") {
    p.approved_by_groups = [...new Set([...p.approved_by_groups, mine])];
    if (p.approved_by_groups.length === 2) p.status = "open";
  } else if (step === "/reject" && p.status === "proposed") {
    Object.assign(p, { status: !p.proposed_by_me ? "rejected" : "cancelled", sheet: null, my_files: [], expires_at: null });
  } else if (step === "/manifest" && p.status === "open") {
    const items = b.items as { name: string; sha256: string }[];
    p.my_files = [...p.my_files.filter((f) => f.staged && !items.some((x) => x.name === f.name)), ...items.map((f) => ({ ...f, staged: false }))];
    p.ready = { ...p.ready, [p.your_side]: false };
  } else if (step === "/inputs" && p.status === "open") {
    const name = new URLSearchParams(qs).get("name");
    p.my_files = p.my_files.map((f) => (f.name === name ? { ...f, staged: true } : f));
    p.ready = { ...p.ready, [p.your_side]: p.my_files.every((f) => f.staged) };
    turn(p);
    return ok({ name });
  } else if (step === "/run" && p.status === "open" && p.all_ready) {
    Object.assign(p, { status: "scored", attempts: p.attempts + 1, sheet_sha256: SHA });
  } else if (step === "/sign" && p.status === "scored") {
    if (b.sheet_sha256 !== p.sheet_sha256) return fail(409, "the sheet changed");
    p.signed_by_groups = [...new Set([...p.signed_by_groups, mine])];
    if (p.signed_by_groups.length === 2) Object.assign(p, { status: "released", sheet: middle(p), released_at: new Date().toISOString(), expires_at: null });
  } else if (step === "/wipe" && ["open", "scored", "released", "failed"].includes(p.status)) Object.assign(p, { status: "wiped", expires_at: null });
  else return fail(409, "that is not possible now");
  return ok(turn(p));
}
