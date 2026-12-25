/** In-memory mock of /v1/makingof: drafts from a small group record, approvals of the exact version, publishing. */
import type { Claim, OptInRow, Story, StoryStatus, TimelineItem } from "../makingof";

type Result = { hit: boolean; out?: unknown; status?: number; error?: string };
type S = {
  id: string; group_id: string; title: string; status: StoryStatus; claims: Claim[]; version: number;
  approved: string[]; declined: Record<string, string>; people: [string, string][]; owner: string;
};

const TIMELINE: TimelineItem[] = [
  { ref: "T1", id: "led:1", at: "2026-03-02T10:00:00Z", kind: "contribution", label: "Idea: first idea about noisy patterns", who: "Ada Okafor", private: false },
  { ref: "T2", id: "led:2", at: "2026-04-11T10:00:00Z", kind: "contribution", label: "Code: wrote the simulation", who: "Lin Haoran", private: false },
];
let stories: S[] = [];
let optins: OptInRow[] = [];
let n = 0;

export function resetMakingof(): void {
  n = 1;
  optins = [];
  stories = [{ id: "st_1", group_id: "g_bayes", title: "How our work on noisy patterns came about", status: "draft", version: 1, owner: "u_lin",
    claims: [{ text: "Ada brought the first idea about noisy patterns.", refs: ["T1"] }, { text: "Lin wrote the simulation a month later.", refs: ["T2"] }],
    approved: ["u_lin"], declined: {}, people: [["u_ada", "Ada Okafor"], ["u_lin", "Lin Haoran"]] }];
}
resetMakingof();

const stamp = (s: S) => `v${s.version}`;
const preview = (s: S) => [s.title, ...s.claims.map((c) => `- ${c.text}`), "Drafted with AI from our group's own record. Everyone named approved this text."].join("\n");

function view(s: S, me: string): Story {
  const open = s.status === "draft" || s.status === "approved";
  const needed = s.people.some(([u]) => u === me);
  return {
    id: s.id, group_id: s.group_id, group_name: "Bayesian reading group", title: s.title, status: s.status, draft_source: "llm", ai_note: "",
    missing_sources: [], version: stamp(s), claims: s.claims, timeline: TIMELINE, rejected_claims: [],
    people: s.people.map(([u, name]) => ({ user_id: u, name, me: u === me, approved: s.approved.includes(u), declined: u in s.declined, note: s.declined[u] ?? "" })),
    notice: "Drafted with AI from our group's own record. Everyone named approved this text.", preview: preview(s),
    can: { edit: open, redraft: open, approve: needed && open && !s.approved.includes(me), decline: needed && open, publish: needed && s.status === "approved",
      keep_private: s.status !== "published" && s.status !== "private", reopen: s.status === "private" || s.status === "retracted",
      unpublish: s.status === "published" && needed, delete: s.status !== "published" && s.owner === me },
  };
}

export function makingofMock(method: string, path: string, body: unknown, me: string, query: Record<string, unknown>): Result {
  const ok = (out: unknown): Result => ({ hit: true, out });
  const err = (status: number, error: string): Result => ({ hit: true, status, error });
  if (method === "GET" && path === "/publishing/manuscripts") return ok([{ id: "ms_1", title: "Noise-induced patterns" }]);
  if (!path.startsWith("/makingof")) return { hit: false };
  const b = (body ?? {}) as Record<string, unknown>;
  if (path === "/makingof/dead-ends") return ok([{ id: "de_1", title: "Coarse grids hide the pattern" }]);
  if (path === "/makingof/optins") {
    if (method === "PUT") optins = [...optins, b as unknown as OptInRow];
    return ok(optins);
  }
  if (path === "/makingof/optins/revoke") {
    optins = optins.filter((o) => !(o.item_id === b.item_id && o.group_id === b.group_id));
    return ok({ removed: 1 });
  }
  if (path === "/makingof/stories" && method === "GET") {
    return ok(stories.filter((s) => !query.group_id || s.group_id === query.group_id).map((s) => ({
      id: s.id, group_id: s.group_id, group_name: "Bayesian reading group", title: s.title, status: s.status, created_at: "2026-12-20T10:00:00Z",
      waiting_count: s.status === "draft" ? s.people.length - s.approved.length : 0,
      waiting_for_me: s.status === "draft" && s.people.some(([u]) => u === me) && !s.approved.includes(me),
    })));
  }
  if (path === "/makingof/stories") {
    const s: S = { id: `st_${++n}`, group_id: String(b.group_id), title: "How our work came about", status: "draft", version: 1, owner: me,
      claims: TIMELINE.map((t) => ({ text: `${t.who} contributed: ${t.label}.`, refs: [t.ref] })), approved: [], declined: {},
      people: [["u_ada", "Ada Okafor"], ["u_lin", "Lin Haoran"]] };
    stories = [s, ...stories];
    return ok(view(s, me));
  }
  const m = /^\/makingof\/stories\/([^/]+)(?:\/([a-z-]+))?$/.exec(path);
  const s = m && stories.find((x) => x.id === m[1]);
  if (!m || !s) return err(404, "story not found");
  const verb = m[2];
  if (method === "DELETE") { stories = stories.filter((x) => x !== s); return ok({ deleted: true }); }
  if ((verb === "approve" || verb === "publish") && b.version !== stamp(s)) return err(409, "the story changed since you read it; look at it again");
  if (verb === "claims") {
    if (b.version && b.version !== stamp(s)) return err(409, "someone else changed the story meanwhile");
    s.claims = b.claims as Claim[];
    s.title = String(b.title ?? s.title);
    s.version += 1;
    s.approved = [];
    s.declined = {};
    s.status = "draft";
  } else if (verb === "approve") {
    s.approved = [...s.approved.filter((u) => u !== me), me];
    delete s.declined[me];
    if (s.people.every(([u]) => s.approved.includes(u))) s.status = "approved";
  } else if (verb === "decline") {
    s.approved = s.approved.filter((u) => u !== me);
    s.declined[me] = String(b.note ?? "");
    s.status = "draft";
  } else if (verb === "publish") s.status = "published";
  else if (verb === "unpublish") { s.status = "retracted"; s.approved = []; }
  else if (verb === "keep-private") { s.status = "private"; s.approved = []; }
  else if (verb === "reopen") s.status = "draft";
  else if (verb === "redraft") { s.version += 1; s.approved = []; s.status = "draft"; }
  return ok(view(s, me));
}
