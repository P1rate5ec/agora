/** In-memory mock of /v1/surveys, following the module's privacy rules (cohorts of min_k or more, small cells,
 * near agreement, no respondent identities). Seeds one live survey from someone else and one sponsored survey waiting for review. */
import { mockOrder, onOrderPaid, openOrder } from "./payments";

type Obj = Record<string, unknown>;
type Q = { id: string; type: string; text: string; required: boolean; options?: string[]; min?: number; max?: number; expected?: string };
type S = Obj & { id: string; owner: string; audience: string; status: string; questions: Q[]; min_k: number; sponsored: boolean };
type Result = { hit: boolean; out?: unknown; status?: number; error?: string; detail?: unknown };

let surveys: S[] = [];
let answers: Record<string, Obj[]> = {};
let answered: Record<string, boolean> = {};
let comments: Obj[] = [];
let prefs = { opted_in: false, interests: [] as string[], show_sponsored: true };
let n = 0;
let paidAvailable = true;
let reactions: Record<string, string> = {};
/** Tests and design walks: pretend paid posting is switched off. */
export function mockPaidPosting(on: boolean): void {
  paidAvailable = on;
}

function base(over: Partial<S>): S {
  return { id: `sv_${++n}`, owner: "u_ada", audience: "agora", group_id: null, title: "", description: "", questions: [], targeting: { fields: [], topics: [] },
    consent_text: "", ethics: {}, raw_export: false, retention_days: 365, min_k: 10, status: "draft", max_responses: 300, duration_days: 30,
    paid: false, price_minor: 0, currency: "CAD", sponsored: false, sponsor_name: "", review_status: null, review_reason: null, review_note: null,
    likes: 0, dislikes: 0, closes_at: null, by: "An Agora research team", ...over } as S;
}

export function resetSurveys(): void {
  n = 0;
  paidAvailable = true;
  reactions = {};
  answers = {};
  answered = {};
  comments = [];
  prefs = { opted_in: false, interests: [], show_sponsored: true };
  surveys = [
    base({ owner: "u_lin", title: "How do you share negative results?", description: "Five minutes, anonymous.", status: "live", paid: true, by: "Lin H.",
      closes_at: new Date(Date.now() + 20 * 86400_000).toISOString(), consent_text: "This survey is for a short report on how researchers share negative results. Answers are anonymous; you can withdraw until it closes.",
      questions: [
        { id: "q1", type: "single", text: "Have you ever published a null result?", required: true, options: ["Yes", "No", "Tried, rejected"] },
        { id: "q2", type: "scale", text: "How useful would a shared registry be?", required: true, min: 1, max: 5 },
        { id: "q3", type: "text", text: "What stops you?", required: false },
      ] }),
    base({ owner: "u_kwame", title: "Lab notebook software in 2027", sponsored: true, sponsor_name: "Notebook Co.", status: "in_review", review_status: "pending", paid: true,
      consent_text: "Market research by Notebook Co. Answers are anonymous and only totals are shared with the sponsor.",
      questions: [{ id: "q1", type: "multi", text: "Which do you use?", required: true, options: ["Paper", "Electronic", "Both"] }] }),
  ];
}
resetSurveys();

const owner = (s: S) => { const { owner: _o, by: _b, ...v } = s; void _o; void _b; return v; };
const pub = (s: S) => ({ id: s.id, audience: s.audience, title: s.title, description: s.description, by: s.sponsored ? s.sponsor_name : s.by, sponsored: s.sponsored,
  label: s.sponsored ? "Sponsored" : null, likes: s.likes, dislikes: s.dislikes, questions: s.questions.map(({ expected: _e, ...q }) => { void _e; return q; }),
  consent_text: s.consent_text, ethics: s.ethics, raw_export: s.raw_export, retention_days: s.retention_days, min_k: s.min_k, closes_at: s.closes_at,
  privacy: `Answers are stored without your name or account. The team sees totals of at least ${s.min_k} people, never who answered.${s.questions.some((q) => q.type === "text") ? " Written answers are shown to them word for word." : ""} You can withdraw your answers until the survey closes.` });

function results(s: S): Obj {
  const rows = answers[s.id] ?? [];
  // Whole cohorts; while open the newest cohort is held back and group polls show nothing (cohorts.py).
  const size = s.audience === "group" ? 5 : Math.max(5, s.min_k);
  const release = s.status === "closed" ? rows.length : s.audience === "group" ? 0 : Math.max(0, Math.floor(rows.length / size) - 1) * size;
  const head = { survey_id: s.id, status: s.status, min_k: s.min_k };
  if (release < s.min_k) return { ...head, released: false, message: s.status === "closed" ? `Fewer than ${s.min_k} people answered, so no results can be shown` : s.audience === "group" ? "Group poll results appear when the poll closes" : `Results appear ${size} answers at a time. The newest answers are always held back, so the first totals show once ${2 * size} people have answered, or when the survey closes with at least ${size}` };
  const used = rows.slice(0, release);
  const cell = (c: number, of: number) => (of && c > of - 3 ? { count: null, label: `${of - 2} or more` } : c === 0 || c >= 3 ? { count: c } : { count: null, label: "fewer than 3" });
  return { ...head, released: true, responses: release, updates_in_batches_of: s.audience === "agora" && s.status !== "closed" ? size : null,
    questions: s.questions.map((q) => {
      const vals = used.map((r) => r[q.id]).filter((v) => v !== undefined);
      if (q.options || q.type === "scale") {
        const opts = q.options ?? Array.from({ length: (q.max ?? 5) - (q.min ?? 1) + 1 }, (_, i) => (q.min ?? 1) + i);
        return { id: q.id, type: q.type, text: q.text, answered: vals.length, withheld: false, options: opts.map((o) => ({ option: o, ...cell(vals.flat().filter((v) => v === o).length, vals.length) })) };
      }
      return { id: q.id, type: q.type, text: q.text, answered: vals.length, ...(q.type === "text" ? { answers: vals.length >= 5 ? vals : [], withheld: vals.length > 0 && vals.length < 5 } : {}) };
    }) };
}

function goLive(s: S): Obj {
  if (s.audience === "agora") Object.assign(s, { paid: true, price_minor: 500 });
  if (s.sponsored) { s.status = "in_review"; s.review_status = "pending"; return { status: "in_review", survey_id: s.id }; }
  s.status = "live";
  s.closes_at = new Date(Date.now() + 30 * 86400_000).toISOString();
  return { status: "live", survey_id: s.id, closes_at: s.closes_at };
}
onOrderPaid((purpose) => {
  const s = surveys.find((x) => `surveys:${x.id}` === purpose && x.status === "draft");
  if (s) goLive(s);
  return !!s;
});

export function surveysMock(method: string, path: string, body: unknown, me: string, query: Obj = {}): Result {
  if (!path.startsWith("/surveys")) return { hit: false };
  const b = (body ?? {}) as Obj;
  const ok = (out: unknown): Result => ({ hit: true, out });
  const err = (status: number, error: string): Result => ({ hit: true, status, error });
  if (method === "GET" && path === "/surveys/pricing") return ok({ group_polls: "free", currency: "CAD", paid_available: paidAvailable, card_available: paidAvailable, agora_survey: { price_minor: 500, max_responses: 300, duration_days: 30 },
    sponsored_survey: { price_minor: 500, max_responses: 300, duration_days: 30, review: "reviewed by Agora before it goes live; refunded if refused" } });
  if (method === "POST" && path === "/surveys") {
    const s = base({ ...(b as Partial<S>), owner: me, min_k: (b.min_k as number) ?? (b.audience === "group" ? 5 : 10) });
    surveys.unshift(s);
    return ok(owner(s));
  }
  if (method === "GET" && path === "/surveys/mine") return ok(surveys.filter((s) => s.owner === me).map(owner));
  if (method === "GET" && path === "/surveys/available") return ok(prefs.opted_in ? surveys.filter((s) => s.status === "live" && s.owner !== me && !answered[s.id])
    .map((s) => ({ id: s.id, title: s.title, audience: s.audience, group_id: s.group_id, by: s.by, questions: s.questions.length, sponsored: s.sponsored, label: s.sponsored ? "Sponsored" : null, likes: s.likes, dislikes: s.dislikes, closes_at: s.closes_at })) : []);
  if (method === "GET" && path === "/surveys/answered") return ok(surveys.filter((s) => answered[s.id]).map((s) => ({ id: s.id, title: s.title, audience: s.audience,
    by: s.sponsored ? s.sponsor_name : s.by, sponsored: s.sponsored, closes_at: s.closes_at, can_withdraw: s.status === "live" || s.status === "paused" })));
  if (path === "/surveys/prefs") {
    if (method === "PUT") prefs = { ...prefs, ...Object.fromEntries(Object.entries(b).filter(([, v]) => v !== undefined && v !== null)) } as typeof prefs;
    return ok(prefs);
  }
  if (method === "GET" && path === "/surveys/review/queue") return ok(surveys.filter((s) => s.review_status === "pending").map((s) => ({ id: s.id, title: s.title, description: s.description,
    sponsor_name: s.sponsor_name, questions: s.questions, consent_text: s.consent_text, targeting: s.targeting, submitted_at: new Date().toISOString(), policy: "Refuse only for direct incitement to violence or illegal content." })));
  let m = /^\/surveys\/comments\/([^/]+)(\/report)?$/.exec(path);
  if (m) {
    const c = comments.find((x) => x.id === m![1]);
    if (!c) return err(404, "comment not found");
    if (m[2]) return ok({ status: "reported" });
    comments = comments.filter((x) => x !== c);
    return ok({ id: c.id, status: "removed" });
  }
  m = /^\/surveys\/([^/]+)(?:\/(.+))?$/.exec(path);
  if (!m) return { hit: false };
  const s = surveys.find((x) => x.id === m![1]);
  const sub = m[2] ?? "";
  if (!s) return err(404, "survey not found");
  const mine = s.owner === me;
  if (sub === "" && method === "GET") return mine ? ok({ ...owner(s), payment: s.status === "draft" ? openOrder(`surveys:${s.id}`) : null }) : err(404, "survey not found");
  if (sub === "" && method === "PATCH") {
    if (!mine) return err(404, "survey not found");
    if (s.status !== "draft") return err(409, "only drafts can be edited");
    Object.assign(s, b);
    return ok(owner(s));
  }
  if (sub === "" && method === "DELETE") { surveys = surveys.filter((x) => x !== s); return ok(undefined); }
  if (sub === "reach") return ok({ survey_id: s.id, reach: "fewer than 25" });
  if (sub === "publish") {
    if (s.status !== "draft") return err(409, "survey is not a draft");
    if ((s.title as string).length < 3 || !s.questions.length) return err(400, "add a title and at least one question first");
    if (s.audience === "agora" && !s.paid && !paidAvailable) return err(503, "billing is not available yet");
    if (s.audience === "agora" && !s.paid && b.pay === "card") {
      const c = mockOrder(`surveys:${s.id}`, me, 500, "CAD");
      return { hit: true, status: 402, error: "payment_required", detail: { status: "payment_required", survey_id: s.id, pay: "card", message: "pay by card", price_minor: 500, currency: "CAD", shortfall_minor: 500, checkout: c } };
    }
    return ok(goLive(s));
  }
  if (sub === "duplicate") {
    if (!mine) return err(404, "survey not found");
    const copy = base({ audience: s.audience, group_id: s.group_id, description: s.description, questions: s.questions, targeting: s.targeting,
      consent_text: s.consent_text, ethics: s.ethics, raw_export: s.raw_export, retention_days: s.retention_days, min_k: s.min_k,
      sponsored: s.sponsored, sponsor_name: s.sponsor_name, duration_days: s.duration_days, owner: me, title: s.title ? `${String(s.title).slice(0, 190)} (copy)` : "" });
    surveys.unshift(copy);
    return ok(owner(copy));
  }
  if (sub === "extend") {
    if (!mine) return err(404, "survey not found");
    if (s.audience !== "group" || s.status !== "live") return err(409, "only an open poll can be extended");
    const days = Number(b.days);
    if ((s.duration_days as number) + days > 90) return err(400, "a poll can run for at most 90 days");
    s.duration_days = (s.duration_days as number) + days;
    s.closes_at = new Date(Date.parse(s.closes_at as string) + days * 86400_000).toISOString();
    return ok(owner(s));
  }
  if (sub === "close") { s.status = "closed"; s.closes_at = new Date().toISOString(); return ok(owner(s)); }
  if (sub === "results") return mine ? ok(results(s)) : err(404, "survey not found");
  if (sub.startsWith("export")) {
    if (s.status !== "closed") return err(409, "close the survey before exporting");
    if (query.format === "csv") {
      if (!results(s).released) return err(409, "nothing can be exported without risking re-identification");
      if (!s.raw_export) return err(409, "the people who answered were not told that single answers can be downloaded: use the summary");
      const ids = s.questions.map((q) => q.id);
      return ok([ids.join(","), ...(answers[s.id] ?? []).map((r) => ids.map((id) => JSON.stringify(r[id] ?? "")).join(","))].join("\n"));
    }
    return ok({ survey: owner(s), summary: results(s), rows: null });
  }
  if (sub === "take") return answered[s.id] ? err(409, "you already answered this survey") : ok(pub(s));
  if (sub === "answers" && method === "POST") {
    if (s.audience === "agora" && !b.consent) return err(400, "please read and accept the consent text first");
    answers[s.id] = [...(answers[s.id] ?? []), b.answers as Obj];
    answered[s.id] = true;
    return ok({ status: "recorded", can_withdraw_until: s.closes_at });
  }
  if (sub === "answers/mine") { delete answered[s.id]; answers[s.id] = (answers[s.id] ?? []).slice(0, -1); return ok({ status: "withdrawn" }); }
  if (sub === "report") return ok({ status: "reported" });
  if (sub === "reaction") {
    const key = `${s.id}:${me}`;
    if (method === "POST") {
      const old = reactions[key];
      const next = String(b.value);
      s.likes = (s.likes as number) - (old === "like" ? 1 : 0) + (next === "like" ? 1 : 0);
      s.dislikes = (s.dislikes as number) - (old === "dislike" ? 1 : 0) + (next === "dislike" ? 1 : 0);
      reactions[key] = next;
    }
    return ok({ survey_id: s.id, likes: s.likes, dislikes: s.dislikes, mine: reactions[key] ?? "none" });
  }
  if (sub === "comments" && method === "GET") return ok(comments.filter((c) => c.survey_id === s.id).map(({ survey_id: _s, ...c }) => { void _s; return c; }));
  if (sub === "comments" && method === "POST") {
    const c = { id: `c_${++n}`, survey_id: s.id, author: "Agora member", mine: true, text: b.text, created_at: new Date().toISOString() };
    comments.push(c);
    const { survey_id: _s, ...v } = c;
    void _s;
    return ok(v);
  }
  if (sub === "review") {
    if (s.review_status !== "pending") return err(409, "this ad is not waiting for review");
    if (b.decision === "approve") { s.review_status = "approved"; s.status = "live"; }
    else {
      if (!["incites_violence", "illegal"].includes(String(b.reason))) return err(400, "an ad can only be refused for: illegal, incites_violence");
      if (String(b.note ?? "").trim().length < 10) return err(400, "say what in the ad breaks the rule (at least 10 characters)");
      s.review_status = "rejected"; s.status = "rejected"; s.review_reason = b.reason; s.review_note = b.note;
    }
    return ok({ survey_id: s.id, review_status: s.review_status, status: s.status });
  }
  return { hit: false };
}
