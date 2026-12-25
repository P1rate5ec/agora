/** In-memory mock of /v1/rosetta: nothing is written until the member agrees to the outside literature search. */
import type { Bridge, Report } from "../rosetta";

type Result = { hit: boolean; out?: unknown; status?: number; error?: string };

const SEARCH_NOTICE = "To find papers, short descriptions of your research problems are sent to OpenAlex, an outside literature search service. They are written from your profile and research, never from fields you marked private. Your name, account and e-mail are not sent.";
const ITEMS: Bridge[] = [{
  key: "k1", problem: "Tracking cells across frames", your_term: "cell tracking", their_term: "optimal transport",
  explanation: "What you call tracking cells between frames, economists call matching two distributions. The same solver applies.",
  paper: { title: "Optimal transport for matching markets", year: 2016, field: "Economics", doi: "10.5555/agora.ot", url: "https://doi.org/10.5555/agora.ot" },
  person: { kind: "member", user_id: "u_lin", display_name: "Lin Haoran" }, feedback: null,
}];

let consent = false;
let written = false;
let feedback: Record<string, Bridge["feedback"]> = {};
let runs = 0;

export function resetRosetta(): void {
  consent = false;
  written = false;
  feedback = {};
  runs = 0;
}

function state(): Report {
  return {
    report_id: written ? "rr_1" : null, items: written ? ITEMS.map((i) => ({ ...i, feedback: feedback[i.key] ?? null })) : [],
    stale: false, generated_at: written ? "2026-12-20T10:00:00Z" : null, state: written ? "ok" : "none",
    sent_queries: written ? ["matching two point clouds between snapshots"] : [], needs_ai_opt_in: false,
    needs_search_consent: !consent, search_consent: consent, search_notice: SEARCH_NOTICE, search_available: true,
    generating: false, runs_left: Math.max(0, 3 - runs), error: null,
    notice: consent ? "Suggested bridges, checked only against real papers returned by a literature search. They can still be wrong or trivial; tell us." : SEARCH_NOTICE,
  };
}

function write(): void {
  written = true;
  runs += 1;
}

export function rosettaMock(method: string, path: string, body: unknown): Result {
  if (!path.startsWith("/rosetta")) return { hit: false };
  const b = (body ?? {}) as Record<string, unknown>;
  const ok = (out: unknown): Result => ({ hit: true, out });
  if (method === "GET" && path === "/rosetta/report") {
    if (consent && !written && runs === 0) write();
    return ok(state());
  }
  if (method === "PUT" && path === "/rosetta/consent") { consent = Boolean(b.search); return ok(state()); }
  if (method === "POST" && path === "/rosetta/report/regenerate") {
    if (!consent) return { hit: true, status: 403, error: "Agree to the literature search first." };
    if (runs >= 3) return { hit: true, status: 429, error: "report regenerated too often; try again tomorrow" };
    write();
    return ok(state());
  }
  if (method === "DELETE" && path === "/rosetta/report") { written = false; feedback = {}; return ok(state()); }
  if (method === "POST" && path === "/rosetta/feedback") {
    feedback[String(b.item_key)] = b.verdict as Bridge["feedback"];
    return ok({ ok: true });
  }
  return { hit: false };
}
