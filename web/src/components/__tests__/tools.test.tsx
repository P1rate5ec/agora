/** The Tools page with one, three and every tool on, the New marker, the card on Home and the first-visit words. */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AllTools from "@/app/(app)/tools/page";
import { AppShell } from "../AppShell";
import { WhatsNew } from "../tools/WhatsNew";
import { PageHeader } from "../ui";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { LAUNCH_CORE, setMockFeatures } from "@/lib/api/mock/features";
import { devSession, setSession } from "@/lib/auth/session";
import { AuthProvider } from "@/lib/auth/AuthProvider";
import { FEATURES } from "@/lib/features";
import type { Channel } from "@/lib/api/features";

let path = "/tools";
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => path, useSearchParams: () => new URLSearchParams() }));

const KEY = "agora.tools.v1.u_ada";
/** This device already knows the launch tools and `known`: anything else that is on is new. */
const seen = (...known: string[]) => localStorage.setItem(KEY, JSON.stringify({ first: Object.fromEntries([...LAUNCH_CORE, ...known].map((m) => [m, 0])), opened: [], told: [], met: [] }));
const on = (...modules: string[]) => setMockFeatures(Object.fromEntries(modules.map((m) => [m, "ga" as Channel])));
const shell = (page: React.ReactNode) => render(<AuthProvider><AppShell>{page}</AppShell></AuthProvider>);
const main = () => within(screen.getByRole("main"));

beforeEach(() => { setMockMode(true); resetMock(); localStorage.clear(); path = "/tools"; setSession(devSession("u_ada")); });

describe("Tools", () => {
  it("with three tools: plain cards with a line each, no search and no filters", async () => {
    on("seal", "vault");
    render(<AllTools />);
    expect(await screen.findByRole("link", { name: /Seals/ })).toHaveAttribute("href", "/seals");
    expect(screen.getAllByRole("listitem").every((li) => li.querySelector(".tool-line")?.textContent)).toBe(true);
    expect(screen.queryByRole("searchbox")).toBeNull();
    expect(screen.queryByRole("group", { name: "Kind of tool" })).toBeNull();
  });
  it("with every tool: groups, filters, and a search that understands what you want to do", async () => {
    on(...FEATURES.map((f) => f.module));
    render(<AllTools />);
    await screen.findByRole("link", { name: /Seals/ });
    expect(screen.getAllByRole("listitem").filter((l) => l.closest(".tools-list"))).toHaveLength(FEATURES.length);
    expect(screen.getByRole("heading", { name: "Research tools" })).toBeInTheDocument();
    await userEvent.type(screen.getByRole("searchbox", { name: "Search tools" }), "journal club");
    expect(screen.getByRole("link", { name: /Paper Rooms/ })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Seals/ })).toBeNull();
    await userEvent.clear(screen.getByRole("searchbox", { name: "Search tools" }));
    await userEvent.type(screen.getByRole("searchbox", { name: "Search tools" }), "zzzz");
    await userEvent.click(screen.getByRole("button", { name: "Show all tools" }));
    expect(screen.getByRole("link", { name: /Seals/ })).toBeInTheDocument();
  });
  it("marks the tool that was switched on since the last visit", async () => {
    seen("seal");
    on("seal", "vault");
    shell(<AllTools />);
    await waitFor(() => expect(main().getByRole("link", { name: /Idea Vault/ })).toHaveTextContent("New"));
    expect(main().getByRole("link", { name: /Seals/ })).not.toHaveTextContent("New");
  });
});

describe("What's new on Home", () => {
  beforeEach(() => { path = "/home"; });
  it("announces a new tool once, and stays closed", async () => {
    seen();
    on("vault");
    const first = shell(<WhatsNew />);
    const card = await screen.findByRole("region", { name: "New in Agora" });
    expect(within(card).getByRole("link", { name: /Idea Vault/ })).toHaveAttribute("href", "/vault");
    await userEvent.click(within(card).getByRole("button", { name: "Close what's new" }));
    expect(screen.queryByRole("region", { name: "New in Agora" })).toBeNull();
    first.unmount();
    shell(<WhatsNew />);
    await screen.findByRole("navigation", { name: "Main" });
    expect(screen.queryByRole("region", { name: "New in Agora" })).toBeNull();
  });
  it("says nothing to a new member, and nothing about tools that are off", async () => {
    on("vault");
    const v = shell(<WhatsNew />);
    await waitFor(() => expect(localStorage.getItem(KEY)).toContain("vault"));
    expect(screen.queryByText("New in Agora")).toBeNull();
    v.unmount();
    localStorage.setItem(KEY, JSON.stringify({ first: { governance: 0, seal: Date.now() }, opened: [], told: [], met: [] }));
    setMockFeatures({});
    shell(<WhatsNew />);
    await screen.findByRole("navigation", { name: "Main" });
    expect(screen.queryByText("New in Agora")).toBeNull();
  });
});

describe("first visit", () => {
  it("explains the tool until 'Got it', and brings it back on request", async () => {
    on("seal");
    path = "/seals";
    shell(<PageHeader title="Seals" subtitle="One line" />);
    const about = await screen.findByRole("complementary", { name: "About Seals" });
    expect(screen.queryByText("One line")).toBeNull();
    await userEvent.click(within(about).getByRole("button", { name: "Got it" }));
    expect(screen.queryByRole("complementary", { name: "About Seals" })).toBeNull();
    expect(screen.getByText("One line")).toBeInTheDocument();
    window.scrollTo = vi.fn() as unknown as typeof window.scrollTo;
    await userEvent.click(screen.getByRole("button", { name: "What is Seals?" }));
    expect(screen.getByRole("complementary", { name: "About Seals" })).toBeInTheDocument();
  });
});
