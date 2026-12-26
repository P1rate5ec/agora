import { afterEach, describe, expect, it } from "vitest";
import { http, request, setMockMode } from "@/lib/api/http";
import { account } from "@/lib/api/account";
import { qaState } from "@/lib/api/mock/qaState";

const at = (search: string) => window.history.replaceState(null, "", `/home${search}`);

describe("design-QA mock state switch (?mockState=error|slow|empty)", () => {
  afterEach(() => { at("?mockState=off"); qaState(); at(""); setMockMode(null); });

  it("makes screen content fail, but keeps the shell's own requests working", async () => {
    setMockMode(true);
    at("?mockState=error");
    await expect(http.get("/matching/suggestions")).rejects.toMatchObject({ status: 503 });
    await expect(http.get("/account/me")).resolves.toMatchObject({ user_id: expect.any(String) });
    at(""); // kept for the tab while navigating
    expect(qaState()).toBe("error");
  });

  it("leaves the shell's boot requests alone, so ?mockState=error does not send a member to onboarding", async () => {
    setMockMode(true);
    at("?mockState=error");
    await expect(http.get("/profile/me")).rejects.toMatchObject({ status: 503 });
    await expect(request("GET", "/profile/me", { boot: true })).resolves.toMatchObject({ onboarding: expect.any(Object) });
    await expect(account.me()).resolves.toMatchObject({ onboarded: true });
  });

  it("empties lists, and ?mockState=off clears it", async () => {
    setMockMode(true);
    at("?mockState=empty");
    expect(await http.get<{ items: unknown[] }>("/matching/suggestions")).toEqual({ items: [] });
    at("?mockState=off");
    expect(qaState()).toBe("off");
    expect((await http.get<{ items: unknown[] }>("/matching/suggestions")).items.length).toBeGreaterThan(0);
  });

  it("shows the other forms an API failure takes", async () => {
    setMockMode(true);
    for (const [state, status] of [["denied", 403], ["gone", 404], ["limit", 429], ["offline", 0]] as const) {
      at(`?mockState=${state}`);
      await expect(http.get("/matching/suggestions")).rejects.toMatchObject({ status });
    }
  });

  it("stress answers with 1,000 rows of awkward names, each with its own id", async () => {
    setMockMode(true);
    at("?mockState=stress");
    const { items } = await http.get<{ items: { user_id: string; display_name: string }[] }>("/matching/suggestions");
    expect(items).toHaveLength(1000);
    expect(new Set(items.map((s) => s.user_id)).size).toBe(1000);
    expect(items.some((s) => /[\u0600-\u06FF]/.test(s.display_name))).toBe(true);
  });

  it("cannot be switched on outside mock mode", () => {
    setMockMode(false);
    at("?mockState=error");
    expect(qaState()).toBe("off");
    expect(window.sessionStorage.getItem("agora.mockState")).toBeNull();
  });
});
