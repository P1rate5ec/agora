import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { forgetBrief, readBriefly } from "../briefly";

const answer = (status: number, body: unknown = {}) => new Response(JSON.stringify(body), { status });
beforeEach(() => forgetBrief());
afterEach(() => vi.unstubAllGlobals());

it("asks once inside the time, and a page that is gone is gone after it", async () => {
  const get = vi.fn().mockResolvedValueOnce(answer(200, { title: "A desk" })).mockResolvedValueOnce(answer(404));
  vi.stubGlobal("fetch", get);
  expect(await readBriefly("/a", 60, 0)).toEqual({ title: "A desk" });
  expect(await readBriefly("/a", 60, 59_000)).toEqual({ title: "A desk" });
  expect(get).toHaveBeenCalledTimes(1);
  expect(await readBriefly("/a", 60, 61_000)).toBeNull();
});

it("does not keep a failure", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(answer(500)).mockResolvedValueOnce(answer(200, { ok: 1 })));
  await expect(readBriefly("/b", 60, 0)).rejects.toThrow("500");
  expect(await readBriefly("/b", 60, 1)).toEqual({ ok: 1 });
});
