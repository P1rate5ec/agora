import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { search, searchHref, isSearchType } from "@/lib/api/search";
import { FOCUS_SEARCH_EVENT, SearchBox } from "../SearchBox";
import SearchPage from "@/app/(app)/search/page";
import { clearRecentSearches } from "../recent";
import { Highlight } from "../Highlight";

const nav = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn(), params: new URLSearchParams() }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: nav.push, replace: nav.replace }),
  usePathname: () => "/search",
  useSearchParams: () => nav.params,
}));

beforeEach(() => {
  setMockMode(true);
  resetMock();
  nav.push.mockReset();
  nav.replace.mockReset();
  nav.params = new URLSearchParams();
  clearRecentSearches();
});

describe("search client", () => {
  it("builds links and checks types", () => {
    expect(searchHref(" kelp ")).toBe("/search?q=kelp");
    expect(searchHref("a b", "people")).toBe("/search?q=a+b&type=people");
    expect(isSearchType("papers")).toBe(true);
    expect(isSearchType("nope")).toBe(false);
  });

  it("mock returns typed results with plain snippets", async () => {
    const r = await search.query("bayesian", "all");
    expect(r.results.length).toBeGreaterThan(0);
    expect(new Set(r.results.map((x) => x.type))).toEqual(new Set(["people", "groups", "posts", "papers", "messages"]));
    for (const x of r.results) expect(Object.keys(x)).toEqual(expect.arrayContaining(["type", "id", "title", "snippet", "url", "score"]));
    expect((await search.query("b")).results).toEqual([]);
  });
});

describe("SearchBox", () => {
  it("goes to /search on Enter and ignores a blank query", async () => {
    const user = userEvent.setup();
    render(<SearchBox compact />);
    const box = screen.getByRole("searchbox", { name: "Search Agora" });
    await user.type(box, "   {Enter}");
    expect(nav.push).not.toHaveBeenCalled();
    await user.clear(box);
    await user.type(box, "plankton{Enter}");
    expect(nav.push).toHaveBeenCalledWith("/search?q=plankton");
  });

  it("focuses itself on the agora:focus-search event and Escape clears it", async () => {
    const user = userEvent.setup();
    render(<SearchBox compact initialQuery="old" />);
    const box = screen.getByRole("searchbox", { name: "Search Agora" });
    expect(box).not.toHaveFocus();
    act(() => { window.dispatchEvent(new Event(FOCUS_SEARCH_EVENT)); });
    expect(box).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(box).toHaveValue("");
  });
});

describe("Search page", () => {
  it("asks for a query when there is none", () => {
    render(<SearchPage />);
    expect(screen.getByRole("list", { name: "Browse" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "All" })).toHaveAttribute("aria-selected", "true");
  });

  it("shows grouped results for all types with escaped snippets", async () => {
    nav.params = new URLSearchParams({ q: "plankton" });
    render(<SearchPage />);
    expect(await screen.findByRole("heading", { name: "Groups" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Plankton Modelling" })).toHaveAttribute("href", "/chats/g_plankton");
    const paper = screen.getByRole("link", { name: /Bayesian calibration of individual-based plankton models/ });
    expect(paper).toHaveAttribute("target", "_blank");
    expect(paper).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getByRole("searchbox")).toHaveValue("plankton");
  });

  it("filters to one tab from the URL and moves between tabs with the keyboard", async () => {
    nav.params = new URLSearchParams({ q: "bayesian", type: "people" });
    const user = userEvent.setup();
    render(<SearchPage />);
    const list = await screen.findByRole("list", { name: "People" });
    expect(within(list).getByRole("link", { name: "Sofía Ramírez" })).toHaveAttribute("href", "/profile/u_sofia");
    expect(screen.queryByRole("heading", { name: "Groups" })).toBeNull();
    const tab = screen.getByRole("tab", { name: "People" });
    tab.focus();
    await user.keyboard("{ArrowRight}");
    expect(screen.getByRole("tab", { name: "Groups" })).toHaveFocus();
    expect(nav.replace).toHaveBeenLastCalledWith("/search?q=bayesian&type=groups");
    await user.keyboard("{Home}");
    expect(nav.replace).toHaveBeenLastCalledWith("/search?q=bayesian");
  });

  it("shows an empty state", async () => {
    nav.params = new URLSearchParams({ q: "zzzzqx" });
    render(<SearchPage />);
    expect(await screen.findByText(/No matches for “zzzzqx”/)).toBeInTheDocument();
  });

  it("shows an error with a retry button", async () => {
    nav.params = new URLSearchParams({ q: "error" });
    render(<SearchPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent(/Search did not work/);
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("a two-letter word searches names only, as a whole word", async () => {
    nav.params = new URLSearchParams({ q: "Li" });
    render(<SearchPage />);
    const list = await screen.findByRole("list", { name: "People" });
    expect(within(list).getByRole("link", { name: "Li Wei" })).toBeInTheDocument();
    expect(within(list).queryByRole("link", { name: "Lin Haoran" })).toBeNull();
  });

  it("shows totals the server sends, people as 20+", async () => {
    nav.params = new URLSearchParams({ q: "bayesian", type: "people" });
    render(<SearchPage />);
    expect(await screen.findByText(/^20\+ people/)).toBeInTheDocument();
  });

  it("offers searches from the member's own profile before typing", async () => {
    render(<SearchPage />);
    expect(await screen.findByRole("list", { name: "Search ideas from your profile" })).toBeInTheDocument();
  });

  it("asks for three characters", () => {
    nav.params = new URLSearchParams({ q: "a" });
    render(<SearchPage />);
    expect(screen.getByText(/3 or more characters/)).toBeInTheDocument();
  });
});

describe("Search page: instant search", () => {
  it("searches shortly after typing stops and keeps the address in step", async () => {
    const spy = vi.spyOn(search, "query");
    const user = userEvent.setup();
    render(<SearchPage />);
    await user.type(screen.getByRole("searchbox", { name: "Search Agora" }), "plank");
    expect(await screen.findByRole("link", { name: "Plankton Modelling" })).toBeInTheDocument();
    // one request for the settled query, not one per key
    expect(spy.mock.calls.filter(([q]) => q === "plank")).toHaveLength(1);
    expect(spy.mock.calls.some(([q]) => q === "pla")).toBe(false);
    expect(nav.replace).toHaveBeenCalledWith("/search?q=plank", { scroll: false });
    spy.mockRestore();
  });

  it("hints instead of erroring on one character, and the clear button empties the field", async () => {
    const user = userEvent.setup();
    render(<SearchPage />);
    const box = screen.getByRole("searchbox", { name: "Search Agora" });
    await user.type(box, "p");
    expect(await screen.findByText(/3 or more characters/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Clear search" }));
    expect(box).toHaveValue("");
    expect(box).toHaveFocus();
    expect(await screen.findByRole("list", { name: "Browse" })).toBeInTheDocument();
  });

  it("remembers searches for this visit only and reruns one from its chip", async () => {
    const user = userEvent.setup();
    render(<SearchPage />);
    const box = screen.getByRole("searchbox", { name: "Search Agora" });
    await user.type(box, "kelp{Enter}");
    await user.click(screen.getByRole("button", { name: "Clear search" }));
    const recent = await screen.findByRole("list", { name: "Recent searches" });
    await user.click(within(recent).getByRole("button", { name: "kelp" }));
    expect(box).toHaveValue("kelp");
    expect(window.localStorage.getItem("agora.recentSearches")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Clear search" }));
    await user.click(await screen.findByRole("button", { name: "Clear recent searches" }));
    expect(screen.queryByRole("list", { name: "Recent searches" })).toBeNull();
  });

  it("marks the matched words as text, never HTML", () => {
    const { container } = render(<p><Highlight text="Bayesian <b>stats</b> for bayes" query="bayes" /></p>);
    expect(container.querySelectorAll("mark")).toHaveLength(2);
    expect(container.querySelector("b")).toBeNull();
    expect(container).toHaveTextContent("Bayesian <b>stats</b> for bayes");
  });
});
