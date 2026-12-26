// Every call the staff screens make must be a route the API has, with a body and query it takes (fixtures/openapi.json).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import api from "./fixtures/openapi.json";
import { validate, type OpenApi, type Operation } from "./openapiCheck";
import { http, setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { resetFeatures, setMockFeatures } from "@/lib/api/mock/features";
import { escrow } from "@/lib/api/escrow";
import { staffOps } from "@/lib/api/staffOps";
import { staffSafety } from "@/lib/api/staffSafety";
import { staffEscrow } from "@/lib/api/staffEscrow";
import { QUEUE_MODULES, runStaffJob, STAFF_JOBS, staffQueues } from "@/lib/api/staffQueues";

const spec = api as unknown as OpenApi;
const WHY = "A reason of enough length";
const SPLIT = { buyer_bps: 2500, seller_bps: 7500, reason: WHY };
/** The operation a concrete path hits, literal paths before templated ones (as the API orders them). */
function operation(method: string, path: string): Operation | undefined {
  const fits = Object.keys(spec.paths).filter((k) => new RegExp(`^${k.replace(/\{[^}]+\}/g, "[^/]+")}$`).test(`/v1${path}`) && spec.paths[k]![method]);
  return fits.length ? spec.paths[fits.sort((a, b) => a.split("{").length - b.split("{").length)[0]!]![method] : undefined;
}
type Calls<T> = { [K in keyof T]: () => Promise<unknown> };

const OPS: Calls<typeof staffOps> = {
  provisioning: () => staffOps.provisioning(), retryProvisioning: () => staffOps.retryProvisioning("u_new1"), retryAllProvisioning: () => staffOps.retryAllProvisioning(),
  erasures: () => staffOps.erasures("in_progress"), retryErasure: () => staffOps.retryErasure("er_1"), engines: () => staffOps.engines("u_lin"),
  resyncEngines: () => staffOps.resyncEngines("u_lin"), resetAgeCheck: () => staffOps.resetAgeCheck("u_lin", WHY), crashes: () => staffOps.crashes(7), health: () => staffOps.health(), deadItems: () => staffOps.deadItems("notify.push"),
  reconcile: () => staffOps.reconcile(), closeDueVotes: () => staffOps.closeDueVotes(), mailHealth: () => staffOps.mailHealth(), safetyChecks: () => staffOps.safetyChecks(), chatSafety: () => staffOps.chatSafety(),
  applyChatSafety: () => staffOps.applyChatSafety(), switches: () => staffOps.switches(), setSwitch: () => staffOps.setSwitch("exports", true, WHY), release: () => staffOps.release(),
  trapHits: () => staffOps.trapHits(), mintTrap: () => staffOps.mintTrap("api_key", "example"), traps: () => staffOps.traps(), retireTrap: () => staffOps.retireTrap("ht_0"),
  markTrapGroup: () => staffOps.markTrapGroup("g_1", "example"), unmarkTrapGroup: () => staffOps.unmarkTrapGroup("g_1"), log: () => staffOps.log(50, 0), accessRequests: () => staffOps.accessRequests(),
  requestAccess: () => staffOps.requestAccess({ action: "x.view", subject_user_ids: ["u_lin"], resource_type: "note", resource_id: "n1", reason: WHY }), decideAccess: () => staffOps.decideAccess("bg_1", true),
  forumText: () => staffOps.forumText("question", "q1"), setForumRemoved: () => staffOps.setForumRemoved("post", "p1", true, WHY),
  revokeAward: () => staffOps.revokeAward("aw_1", WHY), setNod: () => staffOps.setNod("u_lin", true),
};
const ESCROW: Calls<typeof staffEscrow> = {
  queue: () => staffEscrow.queue(), dispute: () => staffEscrow.dispute("dis_1"), reviewFunding: () => staffEscrow.reviewFunding("deal_h1", true, WHY), assignMediator: () => staffEscrow.assignMediator("dis_1", "u_x", WHY),
  applySplit: () => staffEscrow.applySplit("dis_2", SPLIT), resolve: () => staffEscrow.resolve("dis_1", SPLIT), retryPayout: () => staffEscrow.retryPayout("deal_p1", "ms_p1", WHY),
  settleRefund: () => staffEscrow.settleRefund("ref_1", "again", WHY),
  fees: () => staffEscrow.fees("due"), setFee: () => staffEscrow.setFee("fee_1", "invoiced", "A-1"),
};
const QUEUES: Calls<typeof staffQueues> = {
  orgs: () => staffQueues.orgs("all"), setOrg: () => staffQueues.setOrg("mycelia-labs", { status: "suspended" }, WHY), planRequests: () => staffQueues.planRequests(), setPlan: () => staffQueues.setPlan("mycelia-labs", "business", "annual", WHY),
  rejectPlan: () => staffQueues.rejectPlan("pr_1", WHY), reportedTickles: () => staffQueues.reportedTickles(), moderateTickle: () => staffQueues.moderateTickle("canon", "c_r1", "remove", WHY),
  reportedRecords: () => staffQueues.reportedRecords(), moderateRecord: () => staffQueues.moderateRecord("si_r1", "take_down", WHY),
  favors: () => staffQueues.favors(), reviewFavor: () => staffQueues.reviewFavor("fv_1", true), folklore: () => staffQueues.folklore("hidden"), moderateFolklore: () => staffQueues.moderateFolklore("fo_1", "takedown"),
  desks: () => staffQueues.desks("unverified"), deskQuestions: () => staffQueues.deskQuestions(), hideDeskQuestion: () => staffQueues.hideDeskQuestion("fd_1", "dq_1"), verifyDesk: () => staffQueues.verifyDesk("fd_1"),
  takeDownDesk: () => staffQueues.takeDownDesk("fd_1", WHY), restoreDesk: () => staffQueues.restoreDesk("fd_1"), proam: () => staffQueues.proam(), reviewProam: () => staffQueues.reviewProam("pa_1", false, WHY),
  resolveWebhook: () => staffQueues.resolveWebhook("wh_2", "credit_reported", WHY), poolRequests: () => staffQueues.poolRequests(), decidePool: () => staffQueues.decidePool("ct_ask", true, WHY), ledgerCheck: () => staffQueues.ledgerCheck(),
  webhooks: () => staffQueues.webhooks("dead"), retryWebhook: () => staffQueues.retryWebhook("wh_1"), journals: () => staffQueues.journals(), createJournal: () => staffQueues.createJournal("Agora Notes", "Ecology"),
  addBoard: () => staffQueues.addBoard("jo_1", "u_lin", "editor_in_chief"), activateJournal: () => staffQueues.activateJournal("jo_1", "1234-5678"), verdictModels: () => staffQueues.verdictModels(),
  addVerdictModel: () => staffQueues.addVerdictModel({ label: "B", vendor: "Lab", provider: "builtin:standard", zero_retention: false }), changeVerdictModel: () => staffQueues.changeVerdictModel("vm_1", { active: false }), collectVerdicts: () => staffQueues.collectVerdicts("Ecology"), rotateVerdicts: () => staffQueues.rotateVerdicts(),
  reportedSurveys: () => staffQueues.reportedSurveys(), moderateSurvey: () => staffQueues.moderateSurvey("sv_r1", "remove", WHY), skills: () => staffQueues.skills(), revokeSkill: () => staffQueues.revokeSkill("sk_1", WHY),
  operatorTasks: () => staffQueues.operatorTasks(), completeTask: () => staffQueues.completeTask("ot_1", { status: "running", main_ip: "192.0.2.1" }), poolGrant: () => staffQueues.poolGrant("ws_1", 500, WHY),
  workspacesNeedingCare: () => staffQueues.workspacesNeedingCare(), endWorkspace: () => staffQueues.endWorkspace("ws_9", WHY),
  labs: () => staffQueues.labs(), createLab: () => staffQueues.createLab({ name: "New lab", field: "Ecology", capacity: 2, description: "" }), addLabStaff: () => staffQueues.addLabStaff("lab_1", "u_lin", "expert"), updateLab: () => staffQueues.updateLab("lab_1", { capacity: 4, description: "" }), removeLabStaff: () => staffQueues.removeLabStaff("lab_1", "u_lin"),
  budget: () => staffQueues.budget("owner", "u_lin"), setBudget: () => staffQueues.setBudget("system", "system", { daily_tokens: 5, monthly_tokens: 5, daily_usd: 1.5, monthly_usd: 2 }),
};
const SAFETY: Calls<typeof staffSafety> = {
  freezeStatus: () => staffSafety.freezeStatus(), freeze: () => staffSafety.freeze("u_lin", WHY), unfreeze: async () => { await staffSafety.freeze("u_lin", WHY); return staffSafety.unfreeze("u_lin", WHY); }, keepCopy: () => staffSafety.keepCopy("rep_1", WHY),
  evidence: () => staffSafety.evidence(), readEvidence: () => staffSafety.readEvidence("ev_1", WHY), extendEvidence: () => staffSafety.extendEvidence("ev_1", 30, WHY),
};
const ALL: [string, () => Promise<unknown>][] = [
  ...Object.entries(OPS), ...Object.entries(SAFETY), ...Object.entries(ESCROW), ...Object.entries(QUEUES), ["mediatorCases", () => escrow.mediatorCases()],
  ...STAFF_JOBS.map((j): [string, () => Promise<unknown>] => [j.path, () => runStaffJob(j.path)]),
];

beforeEach(() => { setMockMode(true); resetMock(); setMockFeatures(Object.fromEntries([...QUEUE_MODULES, "escrow"].map((m) => [m, "ga" as const]))); });
afterEach(() => { resetFeatures(); setMockMode(null); vi.restoreAllMocks(); });

describe("staff API calls", () => {
  it.each(ALL)("%s matches the API", async (_name, call) => {
    const spies = (["get", "post", "put", "patch", "del"] as const).map((m) => [m, vi.spyOn(http, m).mockResolvedValue({ tasks: [] })] as const);
    await call();
    const hit = spies.find(([, s]) => s.mock.calls.length);
    expect(hit).toBeDefined();
    const [verb, spy] = hit!;
    const [path, arg] = spy.mock.calls[0]! as [string, unknown];
    const op = operation(verb === "del" ? "delete" : verb, path);
    expect(op, path).toBeTruthy();
    if (verb === "get") {
      for (const k of Object.keys((arg as object) ?? {})) expect((op!.parameters ?? []).filter((p) => p.in === "query").map((p) => p.name), `${path}?${k}`).toContain(k);
    } else {
      const schema = op!.requestBody?.content["application/json"]?.schema;
      if (schema && (arg !== undefined || op!.requestBody?.required)) expect(validate(spec, schema, arg)).toEqual([]);
      else expect(arg, `${path} takes no body`).toBeUndefined();
    }
  });

  it.each(ALL)("%s works in the preview", async (_name, call) => {
    await expect(call()).resolves.toBeDefined();
  });

  it("answers 404 in the preview for queues of a feature that is off", async () => {
    resetFeatures();
    await expect(staffQueues.webhooks("dead")).rejects.toMatchObject({ status: 404 });
    await expect(staffEscrow.queue()).rejects.toMatchObject({ status: 404 });
  });
});
