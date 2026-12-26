// Every request the screen can send exists in the API's OpenAPI schema, with a body and query it accepts.
import { afterEach, expect, it, vi } from "vitest";
import api from "@/lib/__tests__/fixtures/openapi.json";
import { validate, type OpenApi, type Schema } from "@/lib/__tests__/openapiCheck";
import { http } from "@/lib/api/http";
import { tally } from "./client";

const spec = api as unknown as OpenApi;
type Call = [method: string, path: string, arg?: unknown];
afterEach(() => vi.restoreAllMocks());

it("matches the API", async () => {
  const calls: Call[] = [];
  for (const m of ["get", "post", "put", "del"] as const) {
    vi.spyOn(http, m).mockImplementation(async (path: string, arg?: unknown) => { calls.push([m === "del" ? "delete" : m, path, arg]); return { warnings: [] } as never; });
  }
  await tally.ask({ text: "Has anyone tried this?", tags: ["a"], k: 3, wording_ok: false, replaces: "q" });
  await tally.checkQuestion("text"); await tally.mine(20); await tally.close("q"); await tally.remove("q"); await tally.groups();
  await tally.inbox("g"); await tally.draft("d"); await tally.checkNote("d", "note"); await tally.report("d", "spam", "");
  await tally.respond("d", { choice: "answer", tried: true, outcome: "mixed", note: "n", wording_ok: true });
  await tally.settings("g"); await tally.saveSettings("g", { opted_out: false, topics: ["t"], topics_only: true });
  await tally.notes("g"); await tally.addNote("g", "text", true); await tally.editNote("n", "text", false); await tally.removeNote("n");
  expect(calls).toHaveLength(Object.keys(tally).length);
  for (const [method, path, arg] of calls) {
    const keys = Object.keys(spec.paths).filter((k) => new RegExp(`^${k.replace(/\{[^}]+\}/g, "[^/]+")}$`).test(`/v1${path}`) && spec.paths[k]![method]);
    const key = keys.sort((a, b) => a.split("{").length - b.split("{").length)[0];
    expect(key, `${method} ${path}`).toBeDefined();
    const op = spec.paths[key!]![method]!;
    if (method === "get") {
      const known = (op.parameters ?? []).filter((p) => p.in === "query").map((p) => p.name);
      expect(Object.keys(arg ?? {}).filter((k) => !known.includes(k)), path).toEqual([]);
    } else {
      const schema = (op as { requestBody?: { content: Record<string, { schema: Schema }> } }).requestBody?.content["application/json"]?.schema;
      if (schema) expect(validate(spec, schema, arg), path).toEqual([]);
      else expect(arg, path).toBeUndefined();
    }
  }
});
