/** Mock of Traveling Analysis (services/agora/modules/travelinganalysis). In-memory state; resets with resetMock(). */
import type { Dataset, Manifest, Package, Result, TravelingEvent, TravelingInfo } from "../traveling";

type Res = { hit: false } | { hit: true; out: unknown; status?: number; error?: string };
const ok = (out: unknown): Res => ({ hit: true, out });
const fail = (status: number, error: string): Res => ({ hit: true, out: null, status, error });
const day = (n: number) => new Date(Date.UTC(2026, 11, 20 + n, 9)).toISOString();
const SHA = "a94f".repeat(16);

const INFO: TravelingInfo = {
  available: true, stand_in: true, languages: ["python"], min_count_floor: 5, max_columns: 20, max_rows: 1000, max_files: 300, max_file_bytes: 1024 * 1024,
  text: "This is a test server: nothing really runs and results are made up. Do not use real data.",
};
const MANIFEST: Manifest = {
  language: "python", entrypoint: "mean_by_region.py", allow_free_text: false,
  output_schema: { max_rows: 20, columns: [{ name: "region", type: "category", values: ["north", "south", "west"] }, { name: "people", type: "count" }, { name: "mean_score", type: "float" }] },
};
const CODE = `import csv, json, sys

rows = list(csv.DictReader(open(sys.argv[1] + "/answers.csv")))
print("group by region, then write one line per region")
`;
const result = (over: Partial<Result>): Result => ({
  result_id: "res_1", status: "pending", columns: ["region", "people", "mean_score"], rows: [["north", 41, 3.2], ["south", 28, 2.9], ["west", null, null]],
  suppressed_cells: 2, violations: [], sha256: SHA, seal_id: null, decided_at: null, ran_at: day(2), error: null, ...over,
});

function base(id: string, over: Partial<Package>): Package {
  return {
    package_id: id, title: "Average score by region", status: "submitted", owner_group_id: "g_bayes", owner_group_name: "Bayesian Methods Reading Group", requester_name: "Lin Haoran",
    dataset_title: "Reader survey 2025", viewer_role: "owner", waiting_for: "owner", next_step: "review", created_at: day(0), your_turn: true,
    description: "I want to compare average scores between regions for a workshop paper.", code_sha256: SHA, code_files: [{ path: "mean_by_region.py", size: CODE.length, sha256: SHA, text: true }], manifest: MANIFEST,
    seal_id: null, min_count: 5, review_note: "", reviewed_at: null, expires_at: day(30), results: [], archive_uploaded: true, can_act: true, earlier_releases: 1, max_releases: 5, ...over,
  };
}
const seedRows = (): Package[] => [
  base("ta_review", {}),
  base("ta_result", { title: "Scores by age band", status: "ran", next_step: "release", reviewed_at: day(1), results: [result({})] }),
  base("ta_mine", { title: "Species counts per site", status: "released", viewer_role: "requester", owner_group_id: "g_reef", owner_group_name: "Reef Ecology Journal Club", requester_name: "Ada Okafor", dataset_title: "Reef transects 2019 to 2025",
    waiting_for: null, next_step: null, your_turn: false, expires_at: null, reviewed_at: day(1), results: [result({ result_id: "res_m", status: "released", decided_at: day(3) })] }),
];
const seedData = (): Dataset[] => [
  { dataset_id: "ds_mine", owner_group_id: "g_bayes", title: "Reader survey 2025", description: "Answers from 412 readers. No names.", group_name: "Bayesian Methods Reading Group", listed: true, mine: true, can_edit: true, ready: true, files: [{ name: "answers.csv", size: 48211, sha256: SHA }] },
  { dataset_id: "ds_reef", owner_group_id: "g_reef", title: "Reef transects 2019 to 2025", description: "One row per dive: site, date, species, count.", group_name: "Reef Ecology Journal Club", listed: true, mine: false, can_edit: false, ready: true },
];
let rows = seedRows();
let data = seedData();
let events: Record<string, TravelingEvent[]> = {};
let n = 0;
export function resetTraveling(): void { rows = seedRows(); data = seedData(); events = {}; n = 0; }

const STEP = { submitted: "review", approved: "run", ran: "release" } as const;
function turn(p: Package): Package {
  const step = p.status === "submitted" && !p.archive_uploaded ? "upload" : STEP[p.status as keyof typeof STEP] ?? null;
  p.next_step = step;
  p.waiting_for = step === "upload" ? "requester" : step ? "owner" : null;
  p.your_turn = p.can_act && p.waiting_for === p.viewer_role;
  if (!step) p.expires_at = null;
  return p;
}
const log = (id: string, action: string) => { (events[id] ??= [{ by: "requester", action: "submitted", at: day(0) }]).push({ by: "you", action, at: new Date().toISOString() }); };

function datasets(method: string, path: string, qs: URLSearchParams, b: Record<string, unknown>, query: Record<string, unknown>, raw: unknown): Res {
  if (path.endsWith("/datasets")) {
    if (method === "GET") return ok(query.group_id ? data.filter((d) => d.owner_group_id === query.group_id) : data);
    const d: Dataset = { dataset_id: `ds_new${++n}`, owner_group_id: String(b.owner_group_id), title: String(b.title), description: String(b.description), group_name: "Bayesian Methods Reading Group", listed: !!b.listed, mine: true, can_edit: true, ready: false, files: [] };
    data = [d, ...data];
    return ok(d);
  }
  const m = /\/datasets\/([^/]+)(\/files)?$/.exec(path);
  const d = m && data.find((x) => x.dataset_id === m[1] && x.can_edit);
  if (!m || !d) return fail(404, "dataset not found");
  if (m[2]) {
    const name = qs.get("name") ?? "";
    d.files = (d.files ?? []).filter((f) => f.name !== name);
    if (method === "POST") d.files.push({ name, size: raw instanceof Blob ? raw.size : 0, sha256: SHA });
    d.ready = d.files.length > 0;
    return ok(d);
  }
  if (method === "DELETE") { data = data.filter((x) => x !== d); return ok({ ok: true }); }
  return ok(Object.assign(d, { title: b.title, description: b.description, listed: b.listed }));
}

export function travelingMock(method: string, full: string, body: unknown, _me: string, query: Record<string, unknown>): Res {
  if (!full.startsWith("/travelinganalysis/")) return { hit: false };
  const [path, qs] = full.split("?") as [string, string | undefined];
  const b = (body ?? {}) as Record<string, unknown>;
  if (path.endsWith("/info")) return ok(INFO);
  if (path.includes("/datasets")) return datasets(method, path, new URLSearchParams(qs), b, query, body);
  if (path.endsWith("/packages") && method === "GET") return ok(rows);
  if (path.endsWith("/packages")) {
    const d = data.find((x) => x.dataset_id === b.data_ref);
    const manifest = b.manifest as Manifest;
    const p = turn(base(`ta_new${++n}`, { title: String(b.title), description: String(b.description), code_sha256: String(b.code_sha256), manifest, viewer_role: "requester", requester_name: "Ada Okafor",
      owner_group_id: String(b.owner_group_id), owner_group_name: d?.group_name ?? null, dataset_title: d?.title ?? null, archive_uploaded: false, code_files: [], created_at: new Date().toISOString() }));
    rows.unshift(p);
    return ok(p);
  }
  const res = /\/results\/([^/]+)\/decide$/.exec(path);
  if (res) {
    const p = rows.find((x) => x.results.some((r) => r.result_id === res[1]));
    const r = p?.results.find((x) => x.result_id === res[1]);
    if (!p || !r || p.status !== "ran") return fail(409, "that is not possible now");
    r.status = b.release ? "released" : "rejected";
    r.decided_at = new Date().toISOString();
    p.status = b.release ? "released" : "result_rejected";
    log(p.package_id, b.release ? "result_released" : "result_rejected");
    turn(p);
    return ok(r);
  }
  const m = /\/packages\/([^/]+)(\/[a-z]+)?$/.exec(path);
  const p = m && rows.find((x) => x.package_id === decodeURIComponent(m[1]!));
  if (!m || !p) return fail(404, "package not found");
  const step = m[2] ?? "";
  if (method === "GET") {
    if (step === "/audit") return ok(events[p.package_id] ?? [{ by: p.viewer_role === "requester" ? "you" : "requester", action: "submitted", at: p.created_at }]);
    if (step === "/code") return ok({ path: String(query.path), text: CODE, truncated: false, hidden_characters: false, size: CODE.length });
    return ok(p);
  }
  if (step === "/archive" && p.status === "submitted") {
    p.archive_uploaded = true;
    p.code_files = [{ path: p.manifest.entrypoint, size: 120, sha256: SHA, text: true }];
  } else if (step === "/review" && p.status === "submitted") {
    if (b.approve && b.code_sha256 !== p.code_sha256) return fail(409, "review the exact code first");
    Object.assign(p, { status: b.approve ? "approved" : "rejected", reviewed_at: new Date().toISOString(), review_note: String(b.note ?? ""), min_count: Number(b.min_count ?? 5) });
  } else if (step === "/run" && p.status === "approved") {
    const r = result({ result_id: `res_${++n}`, ran_at: new Date().toISOString() });
    p.results.push(r);
    p.status = "ran";
    turn(p);
    log(p.package_id, "ran");
    return ok(r);
  } else if (step === "/withdraw" && ["submitted", "approved", "ran"].includes(p.status)) {
    p.status = p.viewer_role === "requester" ? "withdrawn" : "closed";
  } else return fail(409, "that is not possible now");
  log(p.package_id, step === "/archive" ? "archive_uploaded" : p.status);
  return ok(turn(p));
}
