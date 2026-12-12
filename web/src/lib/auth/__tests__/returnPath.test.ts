// Review R4 (fresh sign-in loses the return path), R8 (malformed join link) and R10 (invite token in the return path).
import { afterEach, describe, expect, it, vi } from "vitest";
import { RETURN_TO_TTL_MS, saveReturnTo, takeReturnTo } from "../returnTo";
import { decodeRef } from "@/lib/groupLink";
// Imported up front, not inside the tests: compiling these modules (next/server above all) on a loaded machine took
// longer than a test's own time limit and made the tests flaky. stepUp and the proxy read nothing at import time.
import { startFreshSignIn } from "../stepUp";
import { config as proxyConfig, proxy } from "@/proxy";
import { NextRequest } from "next/server";

vi.mock("../oidc", () => ({ buildAuthorizeUrl: async () => "https://id.test/auth?client_id=web" }));

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  window.sessionStorage.clear();
});

describe("startFreshSignIn (review R4)", () => {
  it("saves the current page before leaving, so sign-in comes back to it", async () => {
    window.history.replaceState(null, "", "/settings?tab=data#data");
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, pathname: "/settings", search: "?tab=data", hash: "#data", assign });
    await startFreshSignIn();
    const target = new URL(assign.mock.calls[0]![0] as string);
    expect(target.searchParams.get("prompt")).toBe("login");
    expect(target.searchParams.get("max_age")).toBe("0");
    expect(takeReturnTo("/home")).toBe("/settings?tab=data#data");
  });
});

describe("return path lifetime (review R10)", () => {
  it("is read once", () => {
    saveReturnTo("/join/abc.defghijklmnopqrstu");
    expect(takeReturnTo("/home")).toBe("/join/abc.defghijklmnopqrstu");
    expect(window.sessionStorage.getItem("agora.returnTo")).toBeNull();
    expect(takeReturnTo("/home")).toBe("/home");
  });

  it("an invite link left behind expires and is removed", () => {
    // Pin the clock: if a millisecond passed between reading it here and saving, the entry would be exactly TTL old.
    const now = 1_700_000_000_000;
    vi.spyOn(Date, "now").mockReturnValue(now);
    saveReturnTo("/join/abc.defghijklmnopqrstu");
    expect(takeReturnTo("/home", now + RETURN_TO_TTL_MS + 1)).toBe("/home");
    expect(window.sessionStorage.getItem("agora.returnTo")).toBeNull();
  });

  it("an old plain-string entry is dropped", () => {
    window.sessionStorage.setItem("agora.returnTo", "/join/abc.defghijklmnopqrstu");
    expect(takeReturnTo("/home")).toBe("/home");
  });
});

describe("join link decoding (review R8)", () => {
  it("decodes escapes and keeps a malformed one as typed instead of throwing", () => {
    expect(decodeRef("g%201")).toBe("g 1");
    expect(decodeRef("%E0%A4%A")).toBe("%E0%A4%A");
    expect(decodeRef(undefined)).toBe("");
  });
});

describe("invite link page sends no Referer (review R10)", () => {
  it("the per-request proxy covers /join/<token> and sets Referrer-Policy: no-referrer", () => {
    const source = proxyConfig.matcher[0]!.source;
    expect(new RegExp(`^${source}$`).test("/join/abc.defghijklmnopqrstu")).toBe(true);
    const res = proxy(new NextRequest("https://agora.test/join/abc.defghijklmnopqrstu"));
    expect(res.headers.get("Referrer-Policy")).toBe("no-referrer");
  });
});
