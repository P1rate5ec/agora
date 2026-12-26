// Every request the app's own code makes goes to a route the API has, every tool has a client, and preview (mock) mode
// answers every read exactly once. The calls are read from the source (./clientCalls), so a screen cannot be left out.
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { join } from "node:path";
import api from "./fixtures/openapi.json";
import { clientCalls, routeOf } from "./clientCalls";
import { FEATURES } from "@/lib/features";
import { request, setMockMode } from "@/lib/api/http";
import { featureMocks, resetMock } from "@/lib/api/mock/router";

const paths = (api as unknown as { paths: Record<string, Record<string, unknown>> }).paths;
const calls = clientCalls(join(process.cwd(), "src"));
// Addresses known only at run time: upload links from the API, and the wrappers whose callers are read instead.
const known = calls.filter((c) => !c.path.startsWith("{}"));
// Parts that must be one of a few words, or an id the mock knows. "Connect your AI" answers its preview inside its client.
const SAMPLES: Record<string, string> = {
  "/requests/{}": "/requests/incoming", "/questions/staff/{}/{}": "/questions/staff/question/x1", "/agents/budgets/{}/{}": "/agents/budgets/group/x1",
  "/governance/proposals/{}": "/governance/proposals/prop_rb_1", "/grantshelf/applications/{}/docs/{}": "/grantshelf/applications/x1/docs/aims_page",
};
const reads = [...new Set(known.filter((c) => c.method === "GET" && c.file !== "lib/api/byoagent.ts").map((c) => SAMPLES[c.path] ?? c.path.replaceAll("{}", "x1")))];

describe("the app's requests", () => {
  it("are found in the source, nearly all of them whole", () => {
    expect(known.length).toBeGreaterThan(1500);
    expect(calls.filter((c) => c.path.startsWith("{}")).length).toBeLessThan(20);
  });
  it("all go to a route the API has", () => {
    expect(known.filter((c) => !routeOf(paths, c)).map((c) => `${c.file}:${c.line} ${c.method} ${c.path}`)).toEqual([]);
  });
  it("cover every tool that has its own screens, item flows included", () => {
    const used = new Set(known.map((c) => routeOf(paths, c)));
    const modules = new Set([...used].map((r) => r?.split("/")[2]));
    expect(FEATURES.filter((f) => f.custom && !modules.has(f.module)).map((f) => f.slug)).toEqual([]);
    for (const [method, path] of [["POST", "/workspaces/{}/storage/upload-url"], ["GET", "/byoagent/agents/{}/group-grants"], ["GET", "/escrow/deals/{}/evidence-pack"]] as const)
      expect(used, path).toContain(routeOf(paths, { method, path }));
  });
});

describe("preview (mock) mode", () => {
  beforeAll(() => { setMockMode(true); resetMock(); });
  afterAll(() => setMockMode(null));
  it("answers every read, so no preview screen shows a missing-route error", async () => {
    const failed: string[] = [];
    for (const p of reads) await request("GET", p).catch((e: Error) => { if (/no route/.test(e.message)) failed.push(p); });
    expect(failed).toEqual([]);
  });
  it("has one owner per read: two features' mocks never claim the same path", async () => {
    const shared: string[] = [];
    for (const p of reads) {
      const owners: string[] = [];
      for (const mock of featureMocks) {
        // "Not found" is no answer: a module's mock may say it for staff routes that the staff mocks, asked first, answer.
        const hit = await Promise.resolve().then(() => mock("GET", p, undefined, "u_ada", {})).then((r) => r.hit && (r as { status?: number }).status !== 404, () => true);
        if (hit) owners.push(mock.name);
      }
      if (owners.length > 1) shared.push(`${p}: ${owners.join(", ")}`);
    }
    expect(shared).toEqual([]);
  });
});
