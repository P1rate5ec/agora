// Every request the Blind Validation and Outside Testers screens can send, against the API's schema (fixtures/openapi.json).
import { beforeEach, describe, expect, it, vi } from "vitest";
import api from "./fixtures/openapi.json";
import { resolve, validate, type OpenApi, type Operation, type Schema } from "./openapiCheck";
import { http } from "@/lib/api/http";
import { blindValidation as bv } from "@/lib/api/blindvalidation";
import { outsideTesters as ot } from "@/lib/api/outsidetesters";

const spec = api as unknown as OpenApi;
type Call = { method: string; path: string; body?: unknown; query?: Record<string, unknown> };
let calls: Call[] = [];
beforeEach(() => {
  calls = [];
  const log = (method: string) => (path: string, x?: unknown) => {
    calls.push({ method, path, ...(method === "get" ? { query: x as Record<string, unknown> } : { body: x }) });
    return Promise.resolve({} as never);
  };
  vi.spyOn(http, "get").mockImplementation(log("get"));
  vi.spyOn(http, "post").mockImplementation(log("post"));
  vi.spyOn(http, "put").mockImplementation(log("put"));
});

function operation(c: Call): { key: string; op: Operation } | null {
  const hits = Object.entries(spec.paths).filter(([k, ops]) => ops[c.method] && new RegExp(`^${k.replace(/\{[^}]+\}/g, "[^/]+")}$`).test(`/v1${c.path}`));
  hits.sort(([a], [b]) => a.split("{").length - b.split("{").length);
  return hits[0] ? { key: hits[0][0], op: hits[0][1][c.method]! } : null;
}
function checkAll(module: string, expected: number) {
  const seen = new Set<string>();
  for (const c of calls) {
    const hit = operation(c);
    expect(hit, `${c.method} /v1${c.path} does not exist`).not.toBeNull();
    seen.add(`${c.method} ${hit!.key}`);
    const names = (hit!.op.parameters ?? []).filter((p) => p.in === "query").map((p) => p.name);
    expect(Object.keys(c.query ?? {}).filter((k) => !names.includes(k))).toEqual([]);
    const raw = (hit!.op as unknown as { requestBody?: { content: Record<string, { schema: Schema }> } }).requestBody?.content["application/json"]?.schema;
    if (raw) expect(validate(spec, resolve(spec, raw), c.body ?? {}), `${c.path} ${JSON.stringify(c.body)}`).toEqual([]);
    else expect(c.body, `${c.path} takes no body`).toBeUndefined();
  }
  const all = Object.entries(spec.paths).filter(([k]) => k.startsWith(`/v1/${module}/`)).flatMap(([k, ops]) => Object.keys(ops).map((m) => `${m} ${k}`));
  expect(all.filter((r) => !seen.has(r)), "routes no screen uses").toEqual([]);
  expect(calls.length).toBe(expected);
}

describe("the trust screens match the API", () => {
  it("blind validation", () => {
    void [bv.options(), bv.mine(), bv.create({ title: "t", field: "", price_minor: 0, currency: "USD", agree_publication: true, result_deadline: "2027-01-31T23:59:00.000Z" }),
      bv.get("s"), bv.sealPrediction("s", { payload_b64: "eA==", custody: "team", commitment: "a".repeat(64) }), bv.labCandidates("s", "x"), bv.inviteLab("s", "u"),
      bv.accept("s"), bv.decline("s"), bv.withdrawInvitation("s"), bv.withdraw("s", "n"), bv.cancel("s"), bv.setDeadline("s", "2027-01-31T23:59:00.000Z"),
      bv.sendProtocol("s", "eA=="), bv.protocol("s"), bv.agreeProtocol("s", "a".repeat(64), null), bv.requestChanges("s", "n"), bv.fund("s"),
      bv.submitResult("s", "eA==", "a".repeat(64)), bv.openPrediction("s", "eA=="), bv.opened("s"), bv.addReading("s", "held", ""), bv.publish("s"),
      bv.published("x"), bv.record("s")];
    checkAll("blindvalidation", 25);
  });
  it("outside testers", () => {
    void [ot.options(), ot.mine(), ot.browse({ q: "a", domain: "reasoning", before: "x" }), ot.arbiterCandidates("g", "x"),
      ot.create({ owner_group_id: "g", title: "t", model_label: "m", domain: "reasoning", field: "f", scope: "s", rules: "r", finding_definition: "d",
        bounty_table: { low: 100 }, currency: "USD", arbiter_id: "u", disclosure_days: 90, triage_days: 14 }),
      ot.get("p"), ot.close("p"), ot.nameArbiter("p", "u"), ot.answerNomination("p", true), ot.resign("p"), ot.setTarget("p", { "main.py": "eA==" }), ot.enroll("p"),
      ot.leave("p"), ot.enrollments("p"), ot.vet("p", "e", false, ""), ot.openRoom("p"), ot.ask("p", "s", "q"), ot.closeRoom("p", "s"), ot.findings("p"),
      ot.submitFinding("p", { title: "t", body: "b", severity: "low", evidence: [{ probe_id: "x", question: "q", answer: "a" }] }),
      ot.triage("p", "f", { decision: "duplicate", note: "", duplicate_of: "x" }), ot.dispute("p", "f", "s"), ot.arbitrate("p", "f", { accept: true, severity: "high", note: "n" }),
      ot.withdrawFinding("p", "f"), ot.disclose("p", "f"), ot.arrangePayout("p", "f"), ot.badge("p"), ot.disclosures("p")];
    checkAll("outsidetesters", 28);
  });
});
