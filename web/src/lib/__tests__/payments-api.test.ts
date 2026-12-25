// Every call of the money screens against the backend's OpenAPI schema (fixtures/openapi.json).
import { afterEach, describe, expect, it, vi } from "vitest";
import api from "./fixtures/openapi.json";
import { validate, type OpenApi, type Operation } from "./openapiCheck";
import { http } from "@/lib/api/http";
import { payments, type PlanIn } from "@/lib/api/payments";

const spec = api as unknown as OpenApi;
/** The operation a concrete path hits, literal paths before templated ones (as the API orders them). */
function operation(method: string, path: string): Operation | undefined {
  const fits = Object.keys(spec.paths).filter((k) => new RegExp(`^${k.replace(/\{[^}]+\}/g, "[^/]+")}$`).test(`/v1${path}`) && spec.paths[k]![method]);
  return fits.length ? spec.paths[fits.sort((a, b) => a.split("{").length - b.split("{").length)[0]!]![method] : undefined;
}
const PLAN: PlanIn = { name: "x", mode: "custom", monthly_amount_minor: 1000, currency: "CAD", payer_user_id: null, shares_bps: { u_a: 10000 } };
const CALLS: Record<Exclude<keyof typeof payments, "statementCsv">, () => unknown> = {
  config: () => payments.config(), myWallets: () => payments.myWallets(), groupWallets: () => payments.groupWallets("g"), myWallet: () => payments.myWallet("CAD"),
  groupWallet: () => payments.groupWallet("g", "CAD"), pool: () => payments.pool(), statement: () => payments.statement("w", { kind: "credit", direction: "in", since: "2026-01-01", until: "2026-02-01" }, "c"),
  topups: () => payments.topups("w"), topUp: () => payments.topUp("w", 500, "card"), lowBalance: () => payments.lowBalance("w", 500, 7), checkout: () => payments.checkout("c"),
  checkCheckout: () => payments.checkCheckout("c"), cancelCheckout: () => payments.cancelCheckout("c"), simulate: () => payments.simulate("c", "paid"), plans: () => payments.plans("g"),
  previewPlan: () => payments.previewPlan("g", PLAN), createPlan: () => payments.createPlan("g", PLAN), changePlan: () => payments.changePlan("p", { active: false }), cancelPlan: () => payments.cancelPlan("p"),
  shares: () => payments.shares("g"), myShares: () => payments.myShares(), openMonth: () => payments.openMonth("g"), payShare: () => payments.payShare("s", "crypto"),
  payShareFromWallet: () => payments.payShareFromWallet("s"), waiveShare: () => payments.waiveShare("s"), askPool: () => payments.askPool("s"),
};
afterEach(() => { vi.restoreAllMocks(); });

describe("payments API calls", () => {
  it.each(Object.entries(CALLS))("%s matches the API", async (_n, call) => {
    const spies = (["get", "post", "put", "patch", "del"] as const).map((m) => [m, vi.spyOn(http, m).mockResolvedValue({})] as const);
    await call();
    const [verb, spy] = spies.find(([, s]) => s.mock.calls.length)!;
    const [path, arg] = spy.mock.calls[0]! as [string, Record<string, unknown> | undefined];
    const op = operation(verb === "del" ? "delete" : verb, path);
    expect(op, path).toBeTruthy();
    if (verb === "get") {
      const known = (op!.parameters ?? []).filter((p) => p.in === "query").map((p) => p.name);
      expect(Object.keys(arg ?? {}).filter((k) => !known.includes(k))).toEqual([]);
      return;
    }
    const schema = op!.requestBody?.content["application/json"]?.schema;
    if (schema) expect(validate(spec, schema, arg)).toEqual([]);
    else expect(arg).toBeUndefined();
  });
});
