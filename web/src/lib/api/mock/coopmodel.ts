/** In-memory mock of /v1/coopmodel for the Co-op Model screen: a co-op of two groups with an open vote, data to check
 * and a released model, plus an invitation to another co-op. The other group agrees with our votes by itself here. */
import type { Action, Application, Coop, DataEntry, Decision, GrantedLicence, Invitation, MyApplication, Place, Rulebook, Round, SentInvite, Statement,
  Version } from "@/components/collab/co-op-model/client";

type Reply = { hit: boolean; out?: unknown; status?: number; error?: string };
type Body = Record<string, unknown>;
const MINE = "g_bayes", THEIRS = "g_coast";
const MINE_NAME = "Bayesian Methods Reading Group", THEIRS_NAME = "Coastal Sensors Lab";
const at = (days: number) => new Date(Date.now() + days * 86_400_000).toISOString();
const STATEMENT = "This is an agreement between the member groups, not a legal entity. It needs legal review before anyone relies on it, "
  + "including the university data rules of each member. It is not legal advice. Agora moves no money.";
const RULES: Rulebook = {
  voting_weights: "equal", ownership_basis: "contribution", exit: { notice_days: 30, data_policy: "exclude_from_future", retain_released_shares: true },
  licence: "custom", licence_text: "Members may use the model for research; outside use needs a council vote.", revenue_split_bps: { reserve: 1000 },
};

interface Box {
  coop: Coop; decisions: Decision[]; data: DataEntry[]; rounds: Round[]; versions: Version[]; licences: GrantedLicence[]; statements: Statement[];
  applicants: Application[]; invites: SentInvite[];
}
interface State { boxes: Box[]; invitations: Invitation[]; mine: MyApplication[]; n: number }
let st: State | null = null;
export function resetCoopmodel(): void { st = null; }

const entry = (id: string, over: Partial<DataEntry>): DataEntry => ({
  id, group_id: MINE, name: "", descriptor: { rights: "We collected it ourselves.", personal_data: "no" }, sha256: "a".repeat(64), weight: 1,
  status: "active", checked_by_group: null, note: "", created_at: at(-20), ...over,
});
const decision = (id: string, action: Action, title: string, over: Partial<Decision>): Decision => ({
  id, proposal_id: `cmp_${id}`, action, title, payload: {}, group_id: MINE, status: "open", outcome: "", closes_at: at(3), created_at: at(0), my_vote: null,
  can_vote: true, needs_every_group: action === "change_rulebook" || action === "dissolve", contribution_ids: [], tally: null, ...over,
});

function seed(): State {
  const coop: Coop = {
    id: "co_tide", name: "Tide gauge model", purpose: "A small model that fills gaps in tide gauge records.", base_model: "An open time-series model",
    rulebook: RULES, rulebook_version: 1, status: "active", training_location: { kind: "workspace" }, statement: STATEMENT, council_group_id: "g_council",
    members: [
      { group_id: MINE, group_name: MINE_NAME, status: "active", representative: "Ada Okafor", units: 1200, leaving_at: null },
      { group_id: THEIRS, group_name: THEIRS_NAME, status: "active", representative: "Kwame Mensah", units: 2400, leaving_at: null },
    ],
    my_groups: [{ group_id: MINE, group_name: MINE_NAME, is_representative: true, is_admin: true, seat_empty: false }], todo: [],
  };
  const weights = { [MINE]: 1200, [THEIRS]: 2400 };
  const box: Box = {
    coop, invites: [], licences: [], statements: [],
    decisions: [
      decision("d2", "license_outsider", "License version 1 to a harbour office", { group_id: THEIRS, payload: { version_id: "v1", licensee: "A harbour office", terms: "One year, for its own forecasts only." } }),
      decision("d1", "release_model", "Release model version 1", { status: "applied", created_at: at(-9), can_vote: false, my_vote: "yes", payload: { version_id: "v1" }, tally: { yes: 2, no: 0, abstain: 0, eligible: 2 } }),
    ],
    data: [
      entry("c1", { name: "Gauge readings 2010 to 2020", weight: 1200, checked_by_group: THEIRS }),
      entry("c2", { group_id: THEIRS, name: "North coast sensors", weight: 2400, checked_by_group: MINE, sha256: "b".repeat(64) }),
      entry("c3", { group_id: THEIRS, name: "South coast sensors", weight: 800, status: "pending", sha256: "c".repeat(64),
        descriptor: { rights: "The harbour office gave us written permission.", description: "Hourly water levels from six sensors.", unit: "one hour", format: "CSV", personal_data: "no" } }),
    ],
    rounds: [{ id: "r1", number: 1, status: "done", location: { kind: "workspace", host_group_id: MINE, simulated: false }, weights, contribution_ids: ["c1", "c2"], changes: [],
      opened_by_group: MINE, reported_sha256: "d".repeat(64), reported_group_id: MINE, note: "Trained on our server for two hours.", created_at: at(-14) }],
    versions: [{ id: "v1", version: 1, sha256: "d".repeat(64), status: "released", shares_bps: { [MINE]: 3333, [THEIRS]: 6667 }, shares_total_bps: 10_000, round_id: "r1",
      ip_record_id: "ip_1", licence: "custom", terms: { licence_text: RULES.licence_text }, evidence: { kind: "second_group", simulated: false }, created_at: at(-10) }],
    applicants: [{ member_id: "m_river", group_id: "g_river", group_name: "River Ecology Group", representative: "Sofía Ramírez", vote_open: false }],
  };
  return {
    boxes: [box], mine: [], n: 0,
    invitations: [{ id: "i1", expires_at: at(12), invited_by: "Lin Haoran", coop: { ...coop, id: "co_cells", name: "Cell image model", purpose: "Count cells in microscope pictures.",
      base_model: "", member_count: 3, public_members: ["Single-cell modelling"] } }],
  };
}

function units(b: Box, ids?: string[]): Record<string, number> {
  const out: Record<string, number> = {};
  for (const d of b.data) if (d.status === "active" && (!ids || ids.includes(d.id))) out[d.group_id] = (out[d.group_id] ?? 0) + d.weight;
  return out;
}
/** Whole parts of `total` by weight; the parts always add up to `total`. */
function split(weights: Record<string, number>, total: number): Record<string, number> {
  const sum = Object.values(weights).reduce((a, x) => a + x, 0);
  const rows = Object.entries(weights).map(([g, w]) => ({ g, whole: Math.floor((total * w) / sum), rest: (total * w) % sum }));
  let left = total - rows.reduce((a, r) => a + r.whole, 0);
  for (const r of [...rows].sort((a, b) => b.rest - a.rest)) if (left-- > 0) r.whole += 1;
  return Object.fromEntries(rows.map((r) => [r.g, r.whole]));
}
function preview(b: Box, v: Version, amount: number) {
  const reserve = Math.floor((amount * b.coop.rulebook.revenue_split_bps.reserve) / 10_000);
  const parts = split(v.shares_bps, amount - reserve);
  return { reserve_minor: reserve, statement_only: true, lines: Object.entries(parts).map(([group_id, amount_minor]) => ({ group_id, amount_minor, share_bps: v.shares_bps[group_id]! })) };
}
function view(b: Box): Coop {
  const u = units(b);
  const open = b.rounds.find((r) => r.status === "planned");
  return {
    ...b.coop, members: b.coop.members.map((m) => ({ ...m, units: u[m.group_id] ?? 0 })),
    todo: [
      ...b.decisions.filter((d) => d.can_vote).map((d) => ({ kind: "vote" as const, id: d.id })),
      ...b.data.filter((d) => d.status === "pending" && d.group_id !== MINE).map((d) => ({ kind: "check_data" as const, id: d.id })),
      ...(open ? [{ kind: "record_result" as const, id: open.id }] : []),
      ...b.applicants.filter((a) => !a.vote_open).map((a) => ({ kind: "decide_application" as const, id: a.member_id })),
    ],
  };
}

const TITLE: Record<Action, string> = {
  admit_member: "Admit a group", start_round: "Start a training round", release_model: "Release a model version", license_outsider: "License a model version",
  end_license: "End a licence", distribute_revenue: "Split income", change_rulebook: "Change the rulebook", dissolve: "Close the co-op",
};
function apply(s: State, b: Box, d: Decision): void {
  const p = d.payload as Body;
  const version = b.versions.find((v) => v.id === p.version_id);
  Object.assign(d, { status: "applied", can_vote: false, tally: { yes: 2, no: 0, abstain: 0, eligible: 2 } });
  if (d.action === "start_round") {
    b.rounds.push({ id: `r${++s.n}n`, number: b.rounds.length + 1, status: "planned", location: { ...(p.location as Round["location"]), host_group_id: MINE, simulated: false },
      weights: units(b), contribution_ids: d.contribution_ids, changes: [], opened_by_group: d.group_id, reported_sha256: null, reported_group_id: null, note: "", created_at: at(0) });
  } else if (d.action === "admit_member") {
    const a = b.applicants.find((x) => x.member_id === p.member_id);
    if (a) b.coop.members.push({ group_id: a.group_id, group_name: a.group_name, status: "active", representative: a.representative, units: 0, leaving_at: null });
    b.applicants = b.applicants.filter((x) => x !== a);
  } else if (d.action === "release_model" && version) Object.assign(version, { status: "released", licence: b.coop.rulebook.licence, terms: { licence_text: b.coop.rulebook.licence_text } });
  else if (d.action === "license_outsider") b.licences.push({ id: `l${++s.n}`, version_id: String(p.version_id), licensee: String(p.licensee), terms: String(p.terms), ended: false, created_at: at(0) });
  else if (d.action === "end_license") b.licences.forEach((l) => { if (l.id === p.license_id) l.ended = true; });
  else if (d.action === "distribute_revenue" && version) {
    b.statements.push({ id: `s${++s.n}`, version_id: version.id, period: String(p.period ?? ""), amount_minor: Number(p.amount_minor), currency: String(p.currency), created_at: at(0),
      ...preview(b, version, Number(p.amount_minor)) });
  } else if (d.action === "change_rulebook") Object.assign(b.coop, { rulebook: p.rulebook, rulebook_version: b.coop.rulebook_version + 1 });
  else if (d.action === "dissolve") b.coop.status = "closed";
}

const places = (): Place[] => [
  { kind: "workspace", ready: true, reason: "", simulated: false },
  { kind: "neutral_ground", ready: false, reason: "No training location is set up: that feature is not switched on here", simulated: false },
  { kind: "ftlab", ready: false, reason: "No training location is set up: that feature is not switched on here", simulated: false },
];

export function coopmodelMock(method: string, path: string, body?: unknown): Reply {
  const vote = /^\/governance\/proposals\/cmp_([^/]+)\/vote$/.exec(path);
  if (!vote && !path.startsWith("/coopmodel/")) return { hit: false };
  const s = (st ??= seed());
  const b = (body ?? {}) as Body;
  const ok = (out: unknown = {}): Reply => ({ hit: true, out });
  const no = (status: number, error: string): Reply => ({ hit: true, status, error });
  if (vote) {
    const box = s.boxes.find((x) => x.decisions.some((d) => d.id === vote[1]));
    const d = box?.decisions.find((x) => x.id === vote[1]);
    if (!box || !d?.can_vote) return no(409, "this vote has ended");
    d.my_vote = b.choice as Decision["my_vote"];
    d.can_vote = false;
    if (b.choice === "yes") apply(s, box, d);
    return ok();
  }
  const [area, id = "", what = "", sub = "", verb = ""] = path.split("/").slice(2);
  const isPreview = what === "revenue";  // the only path with a second plain word
  const key = isPreview ? `${method} coops/:id/revenue/preview` : `${method} ${area}${area === "coops" && id && id !== "mine" ? `/:id${what ? `/${what}` : ""}${sub ? `/:sub/${verb}` : ""}` : id === "mine" ? "/mine" : what ? `/:id/${what}` : ""}`;
  const box = s.boxes.find((x) => (area === "coops" ? x.coop.id === id
    : [...x.data, ...x.rounds, ...x.versions].some((r) => r.id === id)));
  switch (key) {
    case "GET coops/mine": return ok(s.boxes.map((x) => ({ ...x.coop, members: x.coop.members, can_open: true })));
    case "GET invites/mine": return ok(s.invitations);
    case "GET applications/mine": return ok(s.mine);
    case "GET shares/mine": return ok([]);
    case "POST coops": {
      const coop: Coop = { ...seed().boxes[0]!.coop, id: `co_${++s.n}`, name: String(b.name), purpose: String(b.purpose ?? ""), base_model: String(b.base_model ?? ""),
        rulebook: (b.rulebook as Rulebook) ?? RULES };
      coop.members = coop.members.slice(0, 1);
      s.boxes.unshift({ coop, decisions: [], data: [], rounds: [], versions: [], licences: [], statements: [], applicants: [], invites: [] });
      return ok(view(s.boxes[0]!));
    }
    case "POST invites/:id/end":
      s.invitations = s.invitations.filter((i) => i.id !== id);
      s.boxes.forEach((x) => { x.invites = x.invites.filter((i) => i.id !== id); });
      return ok();
    case "POST coops/:id/applications": {
      const i = s.invitations.find((x) => x.coop.id === id);
      if (!i) return no(404, "co-op not found");
      s.invitations = s.invitations.filter((x) => x !== i);
      s.mine.push({ member_id: `m${++s.n}`, group_id: String(b.group_id), group_name: MINE_NAME, status: "pending", coop_id: id, coop_name: i.coop.name });
      return ok();
    }
    case "POST applications/:id/withdraw": s.mine = s.mine.filter((a) => a.member_id !== id); return ok();
  }
  if (!box) return no(404, "co-op not found");
  return inside(s, box, key, id, sub, b, ok, no);
}

function inside(s: State, box: Box, key: string, id: string, sub: string, b: Body, ok: (o?: unknown) => Reply, no: (n: number, e: string) => Reply): Reply {
  const c = box.data.find((x) => x.id === id), r = box.rounds.find((x) => x.id === id);
  const me = box.coop.members.find((m) => m.group_id === MINE)!;
  switch (key) {
    case "GET coops/:id": return ok(view(box));
    case "GET coops/:id/decisions": return ok(box.decisions);
    case "GET coops/:id/contributions": return ok(box.data);
    case "GET coops/:id/rounds": return ok(box.rounds);
    case "GET coops/:id/versions": return ok(box.versions);
    case "GET coops/:id/licenses": return ok(box.licences);
    case "GET coops/:id/statements": return ok(box.statements);
    case "GET coops/:id/applications": return ok(box.applicants);
    case "GET coops/:id/invites": return ok(box.invites);
    case "GET coops/:id/purges": return ok([]);
    case "GET coops/:id/locations": return ok(places());
    case "POST coops/:id/invites": box.invites.push({ id: `i${++s.n}n`, user_id: String(b.user_id), name: b.user_id === "u_lin" ? "Lin Haoran" : "A connection", expires_at: at(14) }); return ok();
    case "POST coops/:id/representative": return ok();
    case "POST coops/:id/leave": me.leaving_at = at(box.coop.rulebook.exit.notice_days); return ok({ left: null, leaving_at: me.leaving_at, notice_days: box.coop.rulebook.exit.notice_days });
    case "POST coops/:id/stay": me.leaving_at = null; return ok();
    case "POST coops/:id/proposals": {
      const action = b.action as Action;
      const d = decision(`n${++s.n}`, action, TITLE[action], { payload: (b.payload as Body) ?? {},
        contribution_ids: action === "start_round" ? box.data.filter((x) => x.status === "active").map((x) => x.id) : [] });
      box.applicants.forEach((a) => { if (a.member_id === d.payload.member_id) a.vote_open = true; });
      box.decisions.unshift(d);
      return ok(d);
    }
    case "POST coops/:id/decisions/:sub/withdraw":
      box.decisions.forEach((d) => { if (d.id === sub) Object.assign(d, { status: "withdrawn", can_vote: false, outcome: "Taken back by the group that opened it." }); });
      return ok();
    case "POST coops/:id/contributions": {
      if (box.data.some((x) => x.sha256 === b.sha256 && x.status !== "withdrawn")) return no(409, "this exact file is already listed in this co-op");
      box.data.push(entry(`c${++s.n}n`, { ...(b as Partial<DataEntry>), status: box.coop.members.length > 1 ? "pending" : "active", created_at: at(0) }));
      return ok(box.data.at(-1));
    }
    case "POST coops/:id/revenue/preview": {
      const v = box.versions.find((x) => x.id === b.version_id);
      return v ? ok(preview(box, v, Number(b.amount_minor))) : no(404, "model version not found");
    }
    case "POST contributions/:id/check": Object.assign(c!, { status: b.accept ? "active" : "rejected", note: b.note, checked_by_group: MINE }); return ok(c);
    case "POST contributions/:id/withdraw": c!.status = "withdrawn"; return ok();
    case "POST rounds/:id/complete": Object.assign(r!, { status: "reported", reported_sha256: b.model_sha256, reported_group_id: MINE, note: b.note }); return ok({ round: r, version: null });
    case "POST rounds/:id/reopen": Object.assign(r!, { status: "planned", reported_sha256: null, reported_group_id: null, note: "", changes: [...r!.changes, { event: "sent_back", group_id: MINE, reason: b.reason }] }); return ok({ round: r, version: null });
    case "POST rounds/:id/cancel": Object.assign(r!, { status: "cancelled", changes: [...r!.changes, { event: "cancelled", reason: b.reason }] }); return ok({ round: r, version: null });
  }
  return no(404, "not found");
}
