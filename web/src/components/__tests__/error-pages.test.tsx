// Error pages: branded, announced, no details of the error; and the crash count that says nothing about the person.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import { renderToString } from "react-dom/server";
import userEvent from "@testing-library/user-event";

const nav = vi.hoisted(() => ({ pathname: "/chats/g_secret42", params: { groupId: "g_secret42" } as Record<string, string | string[]> }));
vi.mock("next/navigation", async (orig) => ({ ...(await orig<object>()), usePathname: () => nav.pathname, useParams: () => nav.params }));

import AppError from "@/app/(app)/error";
import RootError from "@/app/error";
import GlobalError from "@/app/global-error";
import { setMockMode } from "@/lib/api/http";
import { devSession, resetSessionStoreForTests, setSession, clearSession } from "@/lib/auth/session";
import { digestOf, isStaleBuild, reportCrash, resetCrashReportsForTests, routePattern } from "@/lib/crash";
import { setLang } from "@/lib/i18n";
import { CrashOps } from "@/components/staff/ops/CrashOps";
import { staffOps } from "@/lib/api/staffOps";
import { ApiError } from "@/lib/api/http";

const boom = Object.assign(new Error("Cannot read ada@example.org of g_secret42"), { digest: "2338459871" });
let calls: [string, RequestInit][];
beforeEach(() => {
  setMockMode(false);
  resetCrashReportsForTests();
  calls = [];
  vi.stubGlobal("fetch", vi.fn(async (u: string, i: RequestInit) => { calls.push([u, i]); return new Response("{}", { status: 202 }); }));
});
afterEach(() => { setMockMode(null); setLang("en"); clearSession(); resetSessionStoreForTests(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

describe.each([["app", AppError], ["root", RootError]] as const)("%s error page", (_n, Page) => {
  it("is announced, offers a way on, and shows nothing of the error but its code", async () => {
    const retry = vi.fn();
    render(<Page error={boom} retry={retry} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Something went wrong");
    expect(screen.getByRole("heading", { level: 1, name: "Something went wrong" })).toBeInTheDocument();
    expect(document.title).toBe("Something went wrong · Agora");
    expect(screen.getByRole("link", { name: "Go to the start page" })).toHaveAttribute("href", "/");
    expect(screen.getByRole("link", { name: "Contact support" })).toHaveAttribute("href", "/contact");
    expect(screen.getByText("2338459871")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/Cannot read|ada@|secret42|at .*\.tsx?:/);
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(retry).toHaveBeenCalledOnce();
  });

  it("works for a thrown value that is not an Error, and in French", () => {
    act(() => setLang("fr"));
    render(<Page error="oops" retry={() => {}} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Un problème est survenu");
    expect(screen.queryByText(/oops|Code pour/)).toBeNull();
  });
});

it("inside the shell it adds no second main landmark", () => {
  const { unmount } = render(<AppError error={boom} retry={() => {}} />);
  expect(screen.queryByRole("main")).toBeNull();
  unmount();
  render(<RootError error={boom} retry={() => {}} />);
  expect(screen.getByRole("main")).toBeInTheDocument();
});

it("the root one brings its own document and works without router or providers", () => {
  const html = renderToString(<GlobalError error={boom} retry={() => {}} />);
  expect(html).toMatch(/^<html/);
  expect(html).toContain("Something went wrong");
  expect(html).not.toContain("Cannot read");
});

describe("after the server failed to render", () => {
  afterEach(() => { delete window.__AGORA_CONFIG__; document.getElementById("agora-config")?.remove(); document.documentElement.removeAttribute("data-theme"); });
  it("takes the settings and theme from the scripts that never ran, before it reports", async () => {
    const el = document.createElement("script");
    el.id = "agora-config";
    el.type = "text/plain"; // jsdom must not run it either
    el.textContent = 'window.__AGORA_CONFIG__={"apiUrl":"https://api.example.test"};';
    document.head.append(el);
    window.localStorage.setItem("agora.theme", "sumi");
    render(<RootError error={boom} retry={() => {}} />);
    expect(document.documentElement.getAttribute("data-theme")).toBe("sumi");
    await waitFor(() => expect(calls[0]?.[0]).toBe("https://api.example.test/v1/support/crash"));
  });
});

describe("crash count", () => {
  it("sends the pattern and digest only, once, without the sign-in", async () => {
    setSession(devSession("u_ada"));
    const { rerender } = render(<AppError error={boom} retry={() => {}} />);
    rerender(<AppError error={boom} retry={() => {}} />);
    render(<AppError error={boom} retry={() => {}} />);
    await waitFor(() => expect(calls.length).toBe(1));
    const [url, init] = calls[0]!;
    expect(url).toMatch(/\/v1\/support\/crash$/);
    expect(JSON.parse(String(init.body))).toEqual({ route: "/chats/[groupId]", digest: "2338459871" });
    expect(new Headers(init.headers).has("Authorization")).toBe(false);
    expect(init.credentials).toBe("omit");
    expect(init.referrerPolicy).toBe("no-referrer");
  });

  it("turns every address into a pattern the API accepts", () => {
    const api = /^\/$|^(\/([a-z][a-z-]{0,30}|\[([A-Za-z]{1,30}|\.\.\.)\])){1,8}$/;  // support/crashes.py ROUTE
    const cases: [string, Record<string, string> | null, string][] = [
      ["/", {}, "/"], ["/home", {}, "/home"], ["/home/post/9f", { id: "9f" }, "/home/post/[id]"],
      ["/desk/some-lab", { slug: "some-lab" }, "/desk/[slug]"], ["/profile/%C3%A9ve", { userId: "éve" }, "/profile/[userId]"],
      ["/meet/group/abc", { kind: "group", ref: "abc" }, "/meet/[kind]/[ref]"], ["/x/Ada1", {}, "/x/[...]"],
      ["/desk/some-lab", null, "/desk/[...]"], ["/a@b/c", null, "/[...]/[...]"],
    ];
    for (const [path, params, want] of cases) {
      expect(routePattern(path, params), path).toBe(want);
      expect(want).toMatch(api);
    }
  });

  it("a failed report stays silent, and a page load sends a handful at most", async () => {
    const f = vi.fn(async () => { throw new TypeError("offline"); });
    vi.stubGlobal("fetch", f);
    for (let i = 0; i < 9; i += 1) reportCrash({ digest: `d${i}` }, "/home", {});
    await act(async () => { await Promise.resolve(); });
    expect(f).toHaveBeenCalledTimes(5);
  });

  it("a digest that is not a hash is not sent", () => {
    expect(digestOf({ digest: "user ada@example.org" })).toBe("");
    expect(digestOf(null)).toBe("");
  });

  it("knows a page from before the last release", () => {
    expect(isStaleBuild(Object.assign(new Error("x"), { name: "ChunkLoadError" }))).toBe(true);
    expect(isStaleBuild(new Error("Failed to fetch dynamically imported module: /a.js"))).toBe(true);
    expect(isStaleBuild(boom)).toBe(false);
  });
});

describe("staff view of page errors", () => {
  const web = { platform: "web" as const, release: "a1b2" };
  const some = { since: "2026-12-17", days: 7, total: 4, different: 2, releases: [{ ...web, count: 4, kinds: 2, last_day: "2026-12-23" }], items: [
    { ...web, route: "/chats/[groupId]", digest: "2338459871", count: 3, last_day: "2026-12-23" }, { ...web, route: "/home", digest: "", count: 1, last_day: "2026-12-22" }] };

  it("lists patterns with counts and changes the period", async () => {
    const spy = vi.spyOn(staffOps, "crashes").mockResolvedValue(some);
    render(<CrashOps />);
    expect(await screen.findByRole("listitem", { name: "/chats/[groupId]: 3" })).toHaveTextContent("2338459871");
    expect(screen.getByRole("listitem", { name: "/home: 1" })).toHaveTextContent("no code");
    expect(screen.getByRole("region", { name: "Web a1b2" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("radio", { name: "30 days" }));
    await waitFor(() => expect(spy).toHaveBeenLastCalledWith(30));
  });

  it("says when there were none, when it could not load, and when the role does not cover it", async () => {
    const spy = vi.spyOn(staffOps, "crashes").mockResolvedValue({ ...some, total: 0, different: 0, releases: [], items: [] });
    const { unmount } = render(<CrashOps />);
    expect(await screen.findByText(/No error was reported/)).toBeInTheDocument();
    unmount();
    spy.mockRejectedValue(new ApiError(500, "x"));
    const second = render(<CrashOps />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not load: page errors.");
    second.unmount();
    spy.mockRejectedValue(new ApiError(403, "moderators only"));
    render(<CrashOps />);
    expect(await screen.findByText("Staff only")).toBeInTheDocument();
  });
});
