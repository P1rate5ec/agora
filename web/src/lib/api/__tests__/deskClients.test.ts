// Every call the Front Desk and Cold Read screens make exists in the API, with a body its schema accepts.
import { beforeEach, expect, it, vi } from "vitest";
import api from "../../__tests__/fixtures/openapi.json";
import { validate, type OpenApi } from "../../__tests__/openapiCheck";
import { coldread } from "../coldread";
import { frontdesk } from "../frontdesk";
import { ApiError, setMockMode } from "../http";
import { frontdeskMock, resetFrontdesk } from "../mock/frontdesk";
import { notificationLink, type Notification } from "../notifications";

const spec = api as unknown as OpenApi;
/** The route a real path reaches: a literal one before one with placeholders, as the server does. */
function route(method: string, path: string) {
  const holes = (k: string) => k.split("{").length;
  const key = Object.keys(spec.paths).filter((k) => new RegExp(`^${k.replace(/\{\w+\}/g, "[^/]+")}$`).test(`/v1${path}`))
    .sort((a, b) => holes(a) - holes(b)).find((k) => spec.paths[k]![method.toLowerCase()]);
  return key ? spec.paths[key]![method.toLowerCase()]! : null;
}
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
beforeEach(() => { vi.unstubAllGlobals(); setMockMode(false); });

it("matches the API", async () => {
  const f = vi.fn<(url: string, init: RequestInit) => Promise<Response>>(async () => json(200, { user_id: "u", display_name: "U", roles: [] }));
  vi.stubGlobal("fetch", f);
  const answers = { about: "abc", found: "abc", matters: "abc", confused: "abc" };
  const calls: (() => Promise<unknown>)[] = [
    () => frontdesk.mine(), () => frontdesk.get("d"), () => frontdesk.create("10.1/x"), () => frontdesk.settings("d", { away: true, away_message: "x", digest: "daily", ai_answers: true, approve_first: 5, allow_anonymous: false }),
    () => frontdesk.close("d"), () => frontdesk.invite("d", "u"), () => frontdesk.accept("d"), () => frontdesk.removeHelper("d", "u"), () => frontdesk.stats("d"),
    () => frontdesk.preview("d", "q"), () => frontdesk.sendDigest("d"), () => frontdesk.notes("d"), () => frontdesk.addNote("d", { title: "t", body: "b", kind: "faq", quotable: false }),
    () => frontdesk.editNote("d", "n", { quotable: true }), () => frontdesk.deleteNote("d", "n"), () => frontdesk.questions("d", "escalated", 30), () => frontdesk.question("d", "q"),
    () => frontdesk.answer("d", "q", { text: "a", publish: true, save_as_note: true, quotable: false, replace: true }), () => frontdesk.draft("d", "q"), () => frontdesk.approve("d", "q", false),
    () => frontdesk.publish("d", "q", true), () => frontdesk.saveNote("d", "q", false), () => frontdesk.dismiss("d", "q"), () => frontdesk.ignoreAsker("d", "q", true),
    () => frontdesk.reportAsker("d", "q", "spam", ""), () => frontdesk.asked(30), () => frontdesk.ask("s", "q"), () => frontdesk.poll("s", "q", "t"), () => frontdesk.withdraw("s", "q", "t"),
    () => frontdesk.reportPublic("s", "spam", "", "q"),
    () => coldread.me(), () => coldread.volunteer(true), () => coldread.invitations(), () => coldread.open("a"), () => coldread.current("a"), () => coldread.answer("a", answers, true),
    () => coldread.decline("a", true), () => coldread.reportAbstract("a", "other", ""), () => coldread.submit({ title: "t", abstract: "a".repeat(200), target: "anyone" }), () => coldread.mine(30),
    () => coldread.get("s"), () => coldread.close("s"), () => coldread.compare("s"), () => coldread.aiReader("s"), () => coldread.remove("s"), () => coldread.helpful("r", true, ""), () => coldread.reportReading("r", "other", ""),
  ];
  for (const call of calls) {
    f.mockClear();
    await call();
    const [url, init] = f.mock.calls.at(-1)!;
    const u = new URL(url, "http://x");
    const path = u.pathname.replace(/^.*?\/v1/, "");
    const op = route(init.method!, path);
    expect(op, `${init.method} ${path}`).not.toBeNull();
    const known = (op!.parameters ?? []).filter((p) => p.in === "query").map((p) => p.name);
    for (const k of u.searchParams.keys()) expect(known, `${path}?${k}`).toContain(k);
    const schema = op!.requestBody?.content["application/json"]?.schema;
    if (schema) expect(validate(spec, schema, JSON.parse(String(init.body))), path).toEqual([]);
  }
});

it("a reader whose sign-in ran out still asks, as a visitor", async () => {
  const f = vi.fn().mockResolvedValueOnce(json(401, { detail: "expired" })).mockResolvedValueOnce(json(200, { question_id: "q", asker_token: "t" }));
  vi.stubGlobal("fetch", f);
  expect(await frontdesk.ask("s", "why?")).toMatchObject({ asker_token: "t" });
  expect(f.mock.calls[1]![1].headers).not.toHaveProperty("Authorization");
  f.mockResolvedValueOnce(json(401, {})).mockResolvedValueOnce(json(403, { detail: "sign in to ask this desk" }));
  await expect(frontdesk.ask("s", "why?")).rejects.toThrow(ApiError);
});

it("alerts open the right screen", () => {
  const link = (kind: string, data = {}) => notificationLink({ id: "1", kind, source: "agora", title: "", body: "", data, read: false, created_at: "" } as Notification);
  expect(link("frontdesk.question", { desk_id: "d", question_id: "q" })).toBe("/front-desk?desk=d&q=q");
  expect(link("frontdesk.question", { desk_id: "d", digest: true })).toBe("/front-desk?desk=d");
  expect(link("frontdesk.answer", { desk_id: "d", question_id: "q", slug: "s" })).toBe("/front-desk?tab=asked");
  expect(link("frontdesk.helper", { desk_id: "d" })).toBe("/front-desk");
  expect(link("coldread.reading", { submission_id: "s" })).toBe("/cold-read?abstract=s");
  expect(link("coldread.invited", { assignment_id: "a" })).toBe("/cold-read");
});

it("the mock leaves the moderators' routes to the staff mock", () => {
  resetFrontdesk();
  expect(frontdeskMock("GET", "/frontdesk/staff/desks", undefined, "me").hit).toBe(false);
  expect(frontdeskMock("POST", "/frontdesk/desks/desk_1/takedown", {}, "me").hit).toBe(false);
});
