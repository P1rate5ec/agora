// Blind Spot Report, The Making Of and Folklore File use typed clients: every request they make must exist in the
// API schema with a valid body and known query parameters (same check as contract.test.ts).
import { describe, expect, it, vi } from "vitest";
import api from "./fixtures/openapi.json";
import { validate, type OpenApi, type Operation, type Schema } from "./openapiCheck";
import { http, setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { folklore } from "@/lib/api/folklore";
import { makingof } from "@/lib/api/makingof";
import { rosetta } from "@/lib/api/rosetta";

const spec = api as unknown as OpenApi;

function bodySchema(op: { requestBody?: { content: Record<string, { schema: Schema }> } }): Schema | null {
  return op.requestBody?.content["application/json"]?.schema ?? null;
}

type Call = { method: string; path: string; body?: unknown; query?: Record<string, unknown> };
function concrete(method: string, path: string): Operation | null {
  let best: { op: Operation; literal: number } | null = null;
  for (const [key, ops] of Object.entries(spec.paths)) {
    const re = new RegExp(`^${key.replace(/\{[^}]+\}/g, "[^/]+")}$`);
    const op = ops[method.toLowerCase()];
    if (!op || !re.test(`/v1${path}`)) continue;
    const literal = key.split("/").filter((s) => s && !s.startsWith("{")).length;
    if (!best || literal > best.literal) best = { op, literal };
  }
  return best?.op ?? null;
}
async function record(run: () => Promise<unknown>): Promise<Call[]> {
  const calls: Call[] = [];
  const real = { ...http };
  const spies = [
    vi.spyOn(http, "get").mockImplementation((path, query) => { calls.push({ method: "GET", path, query }); return real.get(path, query); }),
    vi.spyOn(http, "post").mockImplementation((path, body) => { calls.push({ method: "POST", path, body }); return real.post(path, body); }),
    vi.spyOn(http, "put").mockImplementation((path, body) => { calls.push({ method: "PUT", path, body }); return real.put(path, body); }),
    vi.spyOn(http, "patch").mockImplementation((path, body) => { calls.push({ method: "PATCH", path, body }); return real.patch(path, body); }),
    vi.spyOn(http, "del").mockImplementation((path) => { calls.push({ method: "DELETE", path }); return real.del(path); }),
  ];
  try { await run(); } finally { spies.forEach((s) => s.mockRestore()); }
  return calls;
}
function check(calls: Call[]) {
  expect(calls.length).toBeGreaterThan(0);
  for (const c of calls) {
    const op = concrete(c.method, c.path);
    expect(op, `${c.method} /v1${c.path} does not exist`).not.toBeNull();
    const known = (op!.parameters ?? []).filter((p) => p.in === "query").map((p) => p.name);
    expect(Object.keys(c.query ?? {}).filter((k) => !known.includes(k)), `${c.method} ${c.path}: unknown query params`).toEqual([]);
    const schema = bodySchema(op!);
    if (schema) expect(validate(spec, schema, c.body ?? {}), `${c.method} ${c.path}: ${JSON.stringify(c.body)}`).toEqual([]);
    else expect(c.body, `${c.method} ${c.path} takes no body`).toBeUndefined();
  }
}

describe("story screens match the API", () => {
  it("Blind Spot Report", async () => {
    setMockMode(true);
    resetMock();
    check(await record(async () => {
      await rosetta.report(); await rosetta.consent(true); await rosetta.report(); await rosetta.regenerate();
      await rosetta.feedback("k1", "useful"); await rosetta.remove();
    }));
  });

  it("The Making Of", async () => {
    setMockMode(true);
    resetMock();
    check(await record(async () => {
      await makingof.list(); await makingof.optins(); const row = { group_id: "g_bayes", item_kind: "deadend" as const, item_id: "p1" }; await makingof.optIn(row); await makingof.optOut(row);
      await makingof.papers("g_bayes");
      const s = await makingof.create("g_bayes", "ms_1");
      const e = await makingof.edit(s.id, s.claims, "A title", s.version);
      await makingof.get(s.id); await makingof.redraft(s.id);
      const v = (await makingof.get(s.id)).version;
      await makingof.approve(s.id, v); await makingof.decline(s.id, "not yet"); await makingof.keepPrivate(s.id); await makingof.reopen(s.id);
      await makingof.publish(e.id, v).catch(() => undefined); await makingof.unpublish(s.id); await makingof.remove(s.id);
    }));
  });

  it("Folklore File", async () => {
    setMockMode(true);
    resetMock();
    check(await record(async () => {
      await folklore.scopes(); await folklore.entries("glow", "instrument", 0); await folklore.mine(); await folklore.reviews();
      const s = await folklore.submit("method", "pattern formation", "Always show the noise sweep first.");
      await folklore.withdraw(s.id); await folklore.vote("fr_1", "confirm"); await folklore.report("fk_1", "wrong");
    }));
  });
});
