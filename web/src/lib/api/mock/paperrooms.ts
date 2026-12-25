/** In-memory mock of /v1/paperrooms: two rooms, one open door, two clubs. "10.0000/missing" is a paper nobody finds. */
import type { Club, Door, Meeting, QueuedPaper, Room } from "../paperrooms";

type Obj = Record<string, unknown>;
type Result = { hit: boolean; out?: unknown; status?: number; error?: string };
const DAY = 86400_000;
const at = (days: number, hour = 15) => { const d = new Date(Date.now() + days * DAY); d.setHours(hour, 0, 0, 0); return d.toISOString(); };
const plus = (iso: string, min: number) => new Date(new Date(iso).getTime() + min * 60_000).toISOString();
const ME = { user_id: "u_ada", is_agent: false, host: true, is_me: true, display_name: "Ada", linkable: true };
const LIN = { user_id: "u_lin", is_agent: false, host: false, is_me: false, display_name: "Lin Hao", linkable: true };

let rooms: Room[] = [];
let doors: Door[] = [];
let clubs: Club[] = [];
let n = 0;

function room(over: Partial<Room>, paper: Partial<Room["paper"]>): Room {
  return { id: `pr_${++n}`, group_id: "g_bayes", audience: "mine", archived: false, is_host: true, summary: "", summary_is_ai: false, summary_state: "ready", summary_hidden: false,
    member_summary: null, questions: ["What is the main claim, and what is it based on?", "What would change your mind about it?", "What would you try next?"], questions_are_ai: false, links: [], members: [ME, LIN], ...over,
    paper: { title: "", abstract: "", authors: [], year: null, doi: null, arxiv_id: null, url: "", details: "found", can_edit: false, ...paper } };
}
const paper = (id: string, title: string, authors: string[], year: number, votes: number, voted: boolean, by: string): QueuedPaper =>
  ({ id, title, url: `https://doi.org/10.5555/${id}`, authors, year, votes, voted, by, can_remove: true });
function meeting(id: string, start: string, p: QueuedPaper | null, status: Meeting["status"] = "scheduled"): Meeting {
  return { id, start_at: start, end_at: plus(start, 60), status, jitsi_url: null, paper_id: p?.id ?? null, paper: p, chosen_by: "organiser", fit: 3, missed: 1, people: 4, suits_me: true };
}

export function resetPaperrooms(): void {
  n = 0;
  rooms = [
    room({ audience: "network", summary: "The authors show that small random changes are enough to create regular patterns in growing tissue. They test this in simulations and find that growth makes the patterns more, not less, stable.", summary_is_ai: true,
      questions_are_ai: true, questions: ["Would the patterns survive in a three-dimensional tissue?", "Which measurement could rule this explanation out?"],
      links: [{ kind: "code", url: "https://github.com/example/patterns" }, { kind: "data", url: "https://zenodo.org/records/1234" }], members: [ME, LIN, { user_id: "a_scribe", is_agent: true, host: false, is_me: false, display_name: "Scribe", linkable: false }] },
    { title: "Noise-induced Turing patterns on growing domains", authors: ["L. Hao", "M. Okafor"], year: 2024, doi: "10.5555/agora.0101", url: "https://doi.org/10.5555/agora.0101",
      abstract: "Pattern formation in growing tissue is usually explained by diffusion-driven instability. We show that intrinsic noise alone can create and stabilise patterns on a growing domain, and that growth widens the range of conditions in which they appear." }),
    room({ summary_state: "off", members: [ME] }, { title: "Field notes on plankton blooms, 1987", authors: ["K. Mensah"], year: 1987, details: "member", can_edit: true }),
  ];
  doors = [{ id: "pr_open", title: "A practical guide to prior sensitivity", year: 2025, authors: ["S. Rossi", "J. Tan"], host: { user_id: "u_lin", display_name: "Lin Hao" }, people: 3 }];
  const a = paper("cp_1", "Priors that say what you mean", ["S. Rossi"], 2023, 3, true, "You");
  const b = paper("cp_2", "When hierarchical models shrink too much", ["J. Tan", "P. Novak"], 2025, 1, false, "Lin Hao");
  const c = paper("cp_0", "Simulation-based calibration, five years on", ["P. Novak"], 2024, 2, true, "You");
  const base = { cadence: "weekly" as const, duration_min: 60, window_days: 3, wake_start: 8, wake_end: 21, timezone: "Europe/Zurich", active: true, archived: false, people: 4, reminders_muted: false };
  clubs = [
    { ...base, id: "jc_1", group_id: "g_bayes", group_name: "Bayesian Methods Reading Group", name: "Friday papers", auto_schedule: false, is_organiser: true, queue: [a, b], sessions: [meeting("cs_1", at(3), c), meeting("cs_0", at(-4), { ...c, id: "cp_x", title: "Bayesian workflow" }, "done")] },
    { ...base, id: "jc_2", group_id: "g_plankton", group_name: "Plankton Modelling", name: "Plankton monthly", cadence: "monthly", auto_schedule: true, is_organiser: false, queue: [], sessions: [] },
  ];
}
resetPaperrooms();

const no = (status: number, error: string): Result => ({ hit: true, status, error });
const yes = (out: unknown = { ok: true }): Result => ({ hit: true, out });
const details = (d: Obj) => ({ title: String(d.title ?? ""), authors: (d.authors as string[]) ?? [], year: (d.year as number) ?? null, abstract: String(d.abstract ?? ""), url: String(d.url ?? "") });
const found = (id: string) => ({ title: `A paper about ${id.replace(/^https?:\/\/(dx\.)?doi\.org\//, "")}`, authors: ["R. Researcher"], year: 2025, url: `https://doi.org/${id.replace(/^https?:\/\/(dx\.)?doi\.org\//, "")}` });

function clubRow(c: Club) {
  const next = c.sessions.find((s) => s.status === "scheduled");
  return { id: c.id, name: c.name, group_id: c.group_id, group_name: c.group_name, cadence: c.cadence, active: c.active, auto_schedule: c.auto_schedule, is_organiser: c.is_organiser, queued: c.queue.length,
    next: next ? { start_at: next.start_at, end_at: next.end_at, title: next.paper?.title ?? null } : null };
}

function clubRoutes(method: string, rest: string, body: Obj, query: Record<string, unknown>): Result {
  if (rest === "") {
    if (method === "GET") return yes({ clubs: clubs.filter((c) => !query.group_id || c.group_id === query.group_id).map(clubRow), more: false });
    const g = String(body.group_id);
    clubs.unshift({ id: `jc_n${++n}`, group_id: g, group_name: g === "g_bayes" ? "Bayesian Methods Reading Group" : "My group", name: String(body.name), cadence: (body.cadence as Club["cadence"]) ?? "weekly", duration_min: Number(body.duration_min ?? 60),
      window_days: 3, wake_start: 8, wake_end: 21, timezone: String(body.timezone ?? "UTC"), auto_schedule: body.auto_schedule === true, active: true, archived: false, is_organiser: true, people: 4, reminders_muted: false, queue: [], sessions: [] });
    return yes(clubs[0]);
  }
  let m = /^\/papers\/([^/]+)(\/vote)?$/.exec(rest);
  if (m) {
    const c = clubs.find((x) => x.queue.some((p) => p.id === m![1]));
    const p = c?.queue.find((x) => x.id === m![1]);
    if (!c || !p) return no(404, "paper not found");
    if (!m[2]) { c.queue = c.queue.filter((x) => x !== p); return yes({ removed: true }); }
    const on = method === "POST";
    if (p.voted !== on) { p.voted = on; p.votes += on ? 1 : -1; }
    c.queue.sort((x, y) => y.votes - x.votes);
    return yes({ votes: p.votes });
  }
  m = /^\/sessions\/([^/]+)(\/cancel)?$/.exec(rest);
  if (m) {
    const c = clubs.find((x) => x.sessions.some((s) => s.id === m![1]));
    const s = c?.sessions.find((x) => x.id === m![1]);
    if (!c || !s) return no(404, "meeting not found");
    if (m[2]) c.sessions = c.sessions.filter((x) => x !== s);
    else if (body.start_at) { s.start_at = String(body.start_at); s.end_at = plus(s.start_at, c.duration_min); }
    return yes({ session_id: s.id });
  }
  m = /^\/([^/]+)(\/\w+)?$/.exec(rest);
  const c = clubs.find((x) => x.id === m?.[1]);
  if (!m || !c) return no(404, "club not found");
  if (!m[2]) { if (method === "PATCH") { Object.assign(c, body); if (body.active === false) c.sessions = c.sessions.filter((s) => s.status === "done"); } return yes(c); }
  if (m[2] === "/reminders") { c.reminders_muted = body.muted === true; return yes({ muted: c.reminders_muted }); }
  if (m[2] === "/times") return yes({ times: [{ start_at: at(4, 16), suits: 4, people: 4, suits_me: true }, { start_at: at(5, 17), suits: 3, people: 4, suits_me: true }, { start_at: at(5, 9), suits: 3, people: 4, suits_me: false }] });
  if (m[2] === "/papers") {
    const d = body.details ? details(body.details as Obj) : found(String(body.identifier));
    if (String(body.identifier).includes("missing")) return no(400, "We could not find this paper. Type in its details instead.");
    const p = { ...paper(`cp_n${++n}`, d.title, d.authors, d.year ?? 2025, 0, false, "You"), url: d.url };
    c.queue.push(p);
    return yes({ id: p.id, title: p.title, url: p.url, found: !body.details });
  }
  if (m[2] === "/sessions" || m[2] === "/schedule") {
    const p = c.queue.find((x) => x.id === body.paper_id) ?? c.queue[0] ?? null;
    c.queue = c.queue.filter((x) => x !== p);
    const s = meeting(`cs_n${++n}`, String(body.start_at ?? at(4, 16)), p);
    c.sessions = [...c.sessions.filter((x) => x.status === "scheduled"), s, ...c.sessions.filter((x) => x.status === "done")];
    return yes({ session_id: s.id, start_at: s.start_at, jitsi_url: null });
  }
  return { hit: false };
}

export function paperroomsMock(method: string, path: string, bodyRaw: unknown, me: string, query: Record<string, unknown>): Result {
  if (!/^\/paperrooms(\/|$)/.test(path)) return { hit: false };
  const body = (bodyRaw ?? {}) as Obj;
  const rest = path.slice("/paperrooms".length);
  if (/^\/clubs(\/|$)/.test(rest)) return rest === "/clubs/run-due" ? { hit: false } : clubRoutes(method, rest.slice("/clubs".length), body, query);
  if (rest === "" && method === "GET") return yes({ rooms: rooms.map((r) => ({ id: r.id, group_id: r.group_id, title: r.paper.title, doi: r.paper.doi, arxiv_id: null, year: r.paper.year, authors: r.paper.authors, people: r.members.length, audience: r.audience, archived: r.archived })), more: false });
  if (rest === "" && method === "POST") {
    const d = body.details ? details(body.details as Obj) : null;
    const r = room({ audience: (body.audience as Room["audience"]) ?? "mine", members: [ME], summary_state: d ? "off" : "unavailable" },
      d ? { ...d, details: "member", can_edit: true } : { ...found(String(body.identifier)), doi: String(body.identifier), abstract: "A short abstract." });
    rooms.unshift(r);
    return yes({ ...r, created: true });
  }
  if (rest === "/lookup") {
    const id = String(query.identifier ?? "");
    if (!/10\.\d{4,}|arxiv|\d{4}\.\d{4,5}/i.test(id)) return no(400, "We could not read that as a paper. Paste a DOI, an arXiv number or a link to either.");
    const missing = id.includes("missing");
    return yes({ found: !missing, doi: missing ? null : id, arxiv_id: null, paper: missing ? null : { ...found(id), has_abstract: true }, my_room_id: rooms.find((r) => r.paper.doi && id.includes(r.paper.doi))?.id ?? null, open_rooms: id.includes("prior") ? doors : [] });
  }
  if (rest === "/open") return yes({ rooms: doors });
  if (rest === "/translate") return yes({ original: body.text, translation: `[${String(body.target_language)}] ${String(body.text)}`, target_language: body.target_language, ai_generated: true });
  if (/^\/maps\//.test(rest)) return yes({ group_id: rest.slice(6), me, members: { u_ada: "You", u_lin: "Lin Hao" }, nodes: [
    { id: "a", title: "Bayesian workflow", url: "https://doi.org/10.5555/a", year: 2020, wrote: [], read: ["u_ada", "u_lin"], proposed_by: ["u_ada"] },
    { id: "b", title: "Priors that say what you mean", url: "https://doi.org/10.5555/b", year: 2023, wrote: [], read: ["u_ada"], proposed_by: ["u_ada"] },
    { id: "c", title: "Noise-induced Turing patterns on growing domains", url: "https://doi.org/10.5555/c", year: 2024, wrote: ["u_lin"], read: ["u_ada"], proposed_by: ["u_lin"] },
    { id: "d", title: "When hierarchical models shrink too much", url: "https://doi.org/10.5555/d", year: 2025, wrote: [], read: ["u_lin"], proposed_by: ["u_lin"] }],
  edges: [{ from: "b", to: "a", kind: "cites" }, { from: "d", to: "a", kind: "cites" }, { from: "d", to: "b", kind: "cites" }] });
  const m = /^\/([^/]+)(\/[\w/]+)?$/.exec(rest);
  if (!m || m[1] === "admin") return { hit: false };
  const door = doors.find((d) => d.id === m[1]);
  if (door && m[2] === "/door") return yes(door);
  if (door && m[2] === "/join") {
    doors = doors.filter((d) => d !== door);
    rooms.unshift(room({ id: door.id, is_host: false, audience: "network", members: [{ ...LIN, host: true }, { ...ME, host: false }] }, { title: door.title, year: door.year, authors: door.authors }));
    return yes(rooms[0]);
  }
  const r = rooms.find((x) => x.id === m[1]);
  if (!r) return no(404, "not found");
  switch (m[2]) {
    case undefined: return yes(r);
    case "/network": return yes({ people: r.paper.doi ? [{ user_id: "u_lin", display_name: "Lin Hao", relation: "wrote", confirmed: true }, { user_id: "u_sofia", display_name: "Sofia Marin", relation: "cited", confirmed: false }] : [] });
    case "/leave": rooms = rooms.filter((x) => x !== r); return yes({ left: true });
    case "/regenerate": return no(429, "A summary was made a moment ago. Please wait a few minutes.");
    case "/audience": r.audience = body.audience as Room["audience"]; return yes(r);
    case "/details": Object.assign(r.paper, details(body), { details: "member" }); return yes(r);
    case "/summary": r.member_summary = body.text ? { text: String(body.text), by: "You", mine: true } : null; return yes(r);
    case "/summary/hidden": r.summary_hidden = body.hidden === true; return yes({ hidden: r.summary_hidden });
    default: return { hit: false };
  }
}
