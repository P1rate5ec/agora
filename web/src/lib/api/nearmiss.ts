// Matches services/agora/modules/nearmiss/router.py.
import { matches } from "@/lib/nearmiss/patterns";
import { http } from "./http";

export type Severity = "low" | "medium" | "high" | "critical";
export interface Rules {
  must_contain: string[]; must_not_contain: string[]; pattern_absent: string[]; description: string;
}
export interface SharedTest { schema: string; prompt: string; property: Rules; severity: Severity; environment: string }
export interface Audience { kind: "group" | "circle" | "all_verified"; group_id?: string | null; circle_id?: string | null }
export interface DraftIn {
  group_id: string; title: string; asked: string; did_wrong: string; why_mattered: string; severity: Severity;
  environment: string; hide: string[]; audience: Audience;
  test: { prompt: string; description: string; must_contain: string[]; must_not_contain: string[]; pattern_absent: string[] };
}
export interface Preview {
  team: { title: string; asked: string; did_wrong: string; why_mattered: string; environment: string };
  shared: SharedTest; redactions: Record<string, number>; check: string[]; digest: string;
}
export interface Report {
  id: string; title: string; asked: string; did_wrong: string; why_mattered: string; severity: Severity;
  status: "waiting" | "shared" | "removed" | "withdrawn"; audience: Audience; test: SharedTest; filed_by_me: boolean;
  other_teams_ran: number | null; other_teams_also_fail: number | null; counts_hidden_below: number;
}
export interface Pool { id: string; name: string; contributing_teams: number; k: number; released: boolean }
export interface TestCase { test_id: string; severity: Severity; audience: Audience["kind"]; test: SharedTest; my_result: "pass" | "fail" | null }
/** `locked`: the group has not shared the `must_share` near-misses it takes to see the tests of circles and all teams. */
export interface TestPage { tests: TestCase[]; total: number; k: number; locked: boolean; must_share: number }
export interface Circle {
  id: string; name: string; status: "invited" | "accepted"; owner: boolean; owner_name: string; join_code?: string;
  /** Groups in it; an invited group sees only who made it and this number. */
  group_count: number;
  groups: { group_id: string; name: string; status: "invited" | "accepted" | "declined" }[];
}
export interface NMSettings { members_may_share: boolean; is_admin: boolean; may_share: boolean; verified: boolean }
export interface NMConfig { k: number; give_to_get: number; checklist: string[]; delay_hours: number }

const e = encodeURIComponent;

export const nearmiss = {
  config: () => http.get<NMConfig>("/nearmiss/config"),
  settings: (g: string) => http.get<NMSettings>("/nearmiss/settings", { group_id: g }),
  setSettings: (g: string, members_may_share: boolean) => http.put<unknown>("/nearmiss/settings", { group_id: g, members_may_share }),
  preview: (body: DraftIn) => http.post<Preview>("/nearmiss/preview", body),
  share: (body: DraftIn, digest: string, checklist: Record<string, boolean>) =>
    http.post<{ id: string }>("/nearmiss/reports", { ...body, digest, checklist }),
  mine: (g: string, offset = 0, limit = 20) => http.get<Report[]>("/nearmiss/reports/mine", { group_id: g, offset, limit }),
  withdraw: (id: string) => http.del<void>(`/nearmiss/reports/${e(id)}`),
  pools: (g: string) => http.get<Pool[]>("/nearmiss/pools", { group_id: g }),
  tests: (g: string, offset = 0) => http.get<TestPage>("/nearmiss/tests", { group_id: g, offset, limit: 20 }),
  result: (g: string, id: string, passed: boolean) => http.post<unknown>(`/nearmiss/tests/${e(id)}/results`, { group_id: g, passed }),
  flag: (g: string, id: string, reason: string) => http.post<unknown>(`/nearmiss/tests/${e(id)}/report`, { group_id: g, reason }),
  circles: (g: string) => http.get<Circle[]>("/nearmiss/circles", { group_id: g }),
  createCircle: (g: string, name: string) => http.post<{ id: string }>("/nearmiss/circles", { group_id: g, name, group_ids: [] }),
  joinCircle: (g: string, code: string) => http.post<unknown>("/nearmiss/circles/join", { group_id: g, code }),
  invite: (circle: string, g: string) => http.post<unknown>(`/nearmiss/circles/${e(circle)}/invites`, { group_id: g }),
  respond: (circle: string, g: string, accept: boolean) => http.post<unknown>(`/nearmiss/circles/${e(circle)}/respond`, { group_id: g, accept }),
  leave: (circle: string, g: string) => http.post<unknown>(`/nearmiss/circles/${e(circle)}/leave`, { group_id: g }),
  newCode: (circle: string) => http.post<{ join_code: string }>(`/nearmiss/circles/${e(circle)}/code`),
  removeGroup: (circle: string, g: string) => http.del<void>(`/nearmiss/circles/${e(circle)}/groups/${e(g)}`),
  deleteCircle: (circle: string) => http.del<void>(`/nearmiss/circles/${e(circle)}`),
};

/** The same pass rule the server applies (release.evaluate): the answer is checked here and never uploaded. */
export function evaluate(rules: Rules, answer: string): boolean {
  const out = answer.slice(0, 20_000);
  const low = out.toLowerCase();
  return rules.must_contain.every((s) => low.includes(s.toLowerCase()))
    && !rules.must_not_contain.some((s) => low.includes(s.toLowerCase()))
    && !rules.pattern_absent.some((p) => matches(p, out));
}
