/** In-memory mock of /v1/neutralground for the Neutral Ground screen: an open room with a program to approve and a
 * result to sign, an invitation, a proposal of ours and a wiped room. The "other group" answers by itself here. */
import type { LogLine, ProposeRoom, ProposeRun, Result, Room, RoomFile, Run } from "@/components/collab/neutral-ground/client";

type Reply = { hit: boolean; out?: unknown; status?: number; error?: string };
const MINE = "g_bayes", THEIRS = "g_open_climate";
const MINE_NAME = "Bayesian Methods Reading Group", THEIRS_NAME = "Open Climate Data Circle";
const at = (days: number) => new Date(Date.now() + days * 86_400_000).toISOString();
const limits = { max_file_bytes: 1_048_576, max_timeout_s: 3600, timeout_s: 600, max_output_files: 50, memory_mb: 1024 };
const PROGRAM = `import csv

def ids(path):
    with open(path, newline="") as f:
        return {row["station_id"] for row in csv.DictReader(f)}

shared = len(ids("/in/a/stations.csv") & ids("/in/b/sites.csv"))
with open("/out/result.txt", "w") as out:
    out.write(f"In both files: {shared if shared >= 5 else 'fewer than 5'}\\n")
`;

interface State { rooms: Room[]; runs: Record<string, Run[]>; logs: Record<string, LogLine[]>; n: number }
let st: State | null = null;
export function resetNeutralground(): void { st = null; }

function room(id: string, over: Partial<Room>): Room {
  return {
    session_id: id, group_a_id: MINE, group_b_id: THEIRS, opened_by_name: "Ada Lovelace", purpose: "", status: "proposed",
    groups: [{ group_id: MINE, name: MINE_NAME, mine: true, slot: "a" }, { group_id: THEIRS, name: THEIRS_NAME, mine: false, slot: "b" }],
    provider: "fake", ttl_days: 14, run_approval: true, managed: false, created_at: at(-1), expires_at: null, wiped_at: null, wipe_reason: null,
    manifest_counts: {}, staged_counts: {}, exports: [], my_group_ids: [MINE], i_am_admin: true, decides_for: MINE, invited: false,
    waiting_for_me: [], limits, my_manifest: [], other_names: [], ...over,
  };
}
const file = (n: number, name: string, group_id = MINE): RoomFile =>
  ({ item_id: `ngf_${n}`, group_id, name, sha256: "a".repeat(64), seal_id: null, size: null, in_room: false, name_shared: true });
const result = (id: string, over: Partial<Result>): Result => ({
  export_id: id, run_id: null, requested_by: null, artifact_name: "result.txt", sha256: null, summary: "", status: "pending", size: null,
  size_band: "under 10 KB", downloadable: false, signed_by_groups: [], released_at: null, created_at: at(-1), ...over,
});
const run = (id: string, over: Partial<Run>): Run => ({
  run_id: id, proposed_by_group: THEIRS, command: ["python", "program.py"], program: PROGRAM, summary: "", status: "proposed", exit_code: null,
  duration_ms: null, timeout_s: 600, output_files: ["result.txt"], approved_by_groups: [THEIRS], info: {}, created_at: at(-0.2), ...over,
});

function seed(): State {
  const open = room("ng_open", {
    status: "open", purpose: "Find out how many weather stations we both have data for, without showing each other the lists.",
    expires_at: at(9), my_manifest: [{ ...file(1, "stations.csv"), size: 48_200, in_room: true }], other_names: ["sites.csv"],
    manifest_counts: { [MINE]: 1, [THEIRS]: 2 }, staged_counts: { [MINE]: 1, [THEIRS]: 2 },
    exports: [result("nge_1", { run_id: "ngr_1", summary: "Counts the years both groups cover", signed_by_groups: [THEIRS] })],
  });
  const invite = room("ng_invite", {
    group_a_id: "g_reef", group_b_id: null, opened_by_name: "Lin Chen", invited: true, my_group_ids: [], decides_for: null, i_am_admin: false,
    groups: [{ group_id: "g_reef", name: "Reef Ecology Journal Club", mine: false, slot: "a" }], my_manifest: undefined, other_names: undefined,
    purpose: "Compare coral survey sites. We would like one number: how many sites we share.", ttl_days: 7,
  });
  return {
    n: 10,
    rooms: [open, invite,
      room("ng_sent", { purpose: "Check whether our two survey samples overlap." }),
      room("ng_old", { status: "wiped", purpose: "Compared trial lists.", created_at: at(-40), wiped_at: at(-20), wipe_reason: "expired" })],
    runs: { ng_open: [run("ngr_1", { status: "succeeded", summary: "Counts the years both groups cover", exit_code: 0, duration_ms: 10_000, approved_by_groups: [MINE, THEIRS], created_at: at(-1) }),
      run("ngr_2", { summary: "Counts how many station ids are in both files" })] },
    logs: { ng_open: [
      { actor_id: "system", group_id: null, action: "run", data: { status: "succeeded" }, at: at(-1) },
      { actor_id: null, group_id: THEIRS, action: "input_staged", data: { count: 1 }, at: at(-2) },
      { actor_id: "u_ada", group_id: MINE, action: "input_staged", data: { count: 1 }, at: at(-3) },
      { actor_id: "system", group_id: null, action: "provisioned", data: {}, at: at(-5) }] },
  };
}

function view(s: State, r: Room): Room {
  const waiting: Room["waiting_for_me"] = [];
  if (r.status === "proposed" && r.invited) waiting.push("accept");
  if (r.status === "open" && r.decides_for) {
    if ((s.runs[r.session_id] ?? []).some((x) => x.status === "proposed" && !x.approved_by_groups.includes(MINE))) waiting.push("approve");
    if (r.exports.some((e) => e.status === "pending" && !e.signed_by_groups.includes(MINE))) waiting.push("sign");
  }
  return { ...r, waiting_for_me: waiting };
}

function finish(s: State, r: Room, x: Run): void {
  x.status = "succeeded"; x.exit_code = 0; x.duration_ms = 10_000;
  for (const name of x.output_files ?? ["Result 1"]) r.exports.push(result(`nge_${++s.n}`, { run_id: x.run_id, artifact_name: name, summary: x.summary, created_at: at(0) }));
}

export function neutralgroundMock(method: string, full: string, body: unknown, _me: string, q: Record<string, unknown> = {}): Reply {
  if (!full.startsWith("/neutralground/")) return { hit: false };
  const s = (st ??= seed());
  const url = new URL(full, "http://mock");
  const path = url.pathname, b = (body ?? {}) as Record<string, unknown>;
  const ok = (out: unknown): Reply => ({ hit: true, out });
  const no = (status: number, error: string): Reply => ({ hit: true, status, error });
  const log = (r: Room, action: string) => { (s.logs[r.session_id] ??= []).unshift({ actor_id: "u_ada", group_id: MINE, action, data: {}, at: at(0) }); };
  if (path === "/neutralground/sessions") {
    if (method === "GET") return ok(Number(q.offset ?? 0) ? [] : s.rooms.map((r) => view(s, r)));
    const p = b as unknown as ProposeRoom;
    const r = room(`ng_${++s.n}`, { purpose: p.purpose, ttl_days: p.ttl_days, run_approval: p.run_approval, created_at: at(0), group_b_id: p.group_b_id ?? null });
    r.groups = [r.groups[0]!, ...(p.group_b_id ? [{ group_id: p.group_b_id, name: p.group_b_id === "g_reef" ? "Reef Ecology Journal Club" : THEIRS_NAME, mine: false, slot: "b" as const }] : [])];
    s.rooms.unshift(r);
    log(r, "proposed");
    return ok(view(s, r));
  }
  let m = /^\/neutralground\/sessions\/([^/]+)(?:\/([a-z]+))?(?:\/([^/]+))?$/.exec(path);
  if (m) {
    const r = s.rooms.find((x) => x.session_id === decodeURIComponent(m![1]!));
    if (!r) return no(404, "session not found");
    const sub = m[2] ?? "", list = (r.my_manifest ??= []);
    const count = () => { r.staged_counts[MINE] = list.filter((f) => f.in_room).length; r.manifest_counts[MINE] = list.length; };
    const outdate = () => { for (const x of s.runs[r.session_id] ?? []) if (x.status === "proposed") x.status = "outdated"; };
    if (method === "GET" && !sub) return ok(view(s, r));
    if (method === "GET" && sub === "runs") return ok(s.runs[r.session_id] ?? []);
    if (method === "GET" && sub === "audit") return ok(Number(q.offset ?? 0) ? [] : s.logs[r.session_id] ?? []);
    if (sub === "accept") {
      if (r.invited && !b.group_id) return no(400, "choose which of your groups accepts");
      Object.assign(r, { status: "open", invited: false, group_b_id: MINE, my_group_ids: [MINE], decides_for: MINE, i_am_admin: true, expires_at: at(r.ttl_days), my_manifest: [], other_names: [],
        groups: [r.groups[0]!, { group_id: MINE, name: MINE_NAME, mine: true, slot: "b" }] });
      log(r, "accepted");
      return ok(view(s, r));
    }
    if (sub === "cancel") { r.status = "cancelled"; log(r, "cancelled"); if (r.invited) { s.rooms = s.rooms.filter((x) => x !== r); return ok({ session_id: r.session_id, status: r.status }); } return ok(view(s, r)); }
    if (r.status !== "open") return no(409, `session is ${r.status}`);
    if (sub === "manifest" && method === "DELETE") { r.my_manifest = list.filter((f) => f.item_id !== m![3]); r.staged_counts[MINE] = r.my_manifest.filter((f) => f.in_room).length; outdate(); log(r, "file_removed"); return ok(view(s, r)); }
    if (sub === "manifest") {
      for (const it of b.items as { name: string; sha256: string; name_shared: boolean }[]) {
        const old = list.findIndex((f) => f.name === it.name);
        const f = { ...file(++s.n, it.name), sha256: it.sha256, name_shared: it.name_shared };
        if (old >= 0) list[old] = f; else list.push(f);
      }
      count(); log(r, "manifest");
      return ok(view(s, r));
    }
    if (sub === "inputs") {
      const f = list.find((x) => x.name === url.searchParams.get("name"));
      if (!f) return no(400, "content does not match a sealed manifest item of your group (same name and sha256)");
      f.in_room = true; f.size = Number(b.size ?? 0);
      count(); outdate(); log(r, "input_staged");
      return ok({ slot: "a", sha256: f.sha256, size: f.size });
    }
    if (sub === "runs") {
      const p = b as unknown as ProposeRun;
      const x = run(`ngr_${++s.n}`, { proposed_by_group: MINE, approved_by_groups: [MINE], program: p.program ?? null, command: p.program ? ["python", "program.py", ...(p.args ?? [])] : p.command ?? [],
        summary: p.summary, timeout_s: p.timeout_s ?? 600, output_files: p.output_files, created_at: at(0) });
      (s.runs[r.session_id] ??= []).push(x);
      log(r, "run_proposed");
      if (!r.run_approval) finish(s, r, x);
      return ok(x);
    }
    if (sub === "exports") {
      const e = result(`nge_${++s.n}`, { artifact_name: String(b.artifact_name), sha256: String(b.sha256), summary: String(b.summary ?? ""), size_band: null, created_at: at(0) });
      r.exports.push(e); log(r, "export_requested");
      return ok(e);
    }
    if (sub === "wipe") {
      Object.assign(r, { status: "wiped", wiped_at: at(0), wipe_reason: "requested", staged_counts: {} });
      for (const e of r.exports) { if (e.status === "pending") e.status = "voided"; e.downloadable = false; }
      for (const x of s.runs[r.session_id] ?? []) if (x.status === "proposed") x.status = "voided";
      log(r, "wiped");
      return ok(view(s, r));
    }
    return { hit: false };
  }
  m = /^\/neutralground\/runs\/([^/]+)\/(approve|decline)$/.exec(path);
  if (m) {
    for (const r of s.rooms) {
      const x = (s.runs[r.session_id] ?? []).find((y) => y.run_id === m![1]);
      if (!x) continue;
      if (x.status !== "proposed") return no(409, `run is ${x.status}`);
      if (m[2] === "decline") { x.status = x.approved_by_groups.includes(MINE) ? "withdrawn" : "declined"; log(r, `run_${x.status}`); return ok(x); }
      x.approved_by_groups = [...x.approved_by_groups, MINE]; log(r, "run_approved"); finish(s, r, x);
      return ok(x);
    }
    return no(404, "run not found");
  }
  m = /^\/neutralground\/exports\/([^/]+)\/(sign|decline|content)$/.exec(path);
  if (m) {
    for (const r of s.rooms) {
      const e = r.exports.find((y) => y.export_id === m![1]);
      if (!e) continue;
      if (m[2] === "content") return e.downloadable ? ok("In both files: 41\n") : no(403, "both groups must sign before the content can be read");
      if (e.status !== "pending") return no(409, `export is ${e.status}`);
      if (m[2] === "decline") { e.status = "declined"; log(r, "export_declined"); return ok(e); }
      e.signed_by_groups = [...e.signed_by_groups, MINE]; log(r, "export_signed");
      if (e.signed_by_groups.length === 2) Object.assign(e, { status: "released", downloadable: !!e.run_id, size: e.run_id ? 18 : null, sha256: e.sha256 ?? "b".repeat(64), released_at: at(0) });
      return ok(e);
    }
    return no(404, "export not found");
  }
  return { hit: false };
}
