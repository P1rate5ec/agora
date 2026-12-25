import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError, setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { Toaster, clearToasts } from "@/components/kit";
import { axeViolations } from "@/test/axe";
import { AssistsScreen } from "./AssistsScreen";
import { ProfileBlock } from "./ProfileBlock";
import { VerifyAssist } from "./VerifyAssist";
import { assists, linkHref } from "./api";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/assists" }));

const TEXT = "Found the unit error in my flux calculation, which unblocked the whole second chapter of my thesis.";
const view = (to: string | null = null) => render(<><AssistsScreen to={to} /><Toaster /></>);

describe("Assists screens", () => {
  beforeEach(() => { vi.restoreAllMocks(); setMockMode(true); resetMock(); });
  afterEach(() => { setMockMode(null); clearToasts(); });

  it("opens on what needs an answer, accepts hidden or shown, and can hide again", async () => {
    const user = userEvent.setup();
    const { container } = view();
    const list = await screen.findByRole("list", { name: "Thank-yous you received" });
    expect(within(list).getByText("Your turn:")).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
    await user.click(within(list).getByRole("checkbox", { name: "Show it on my profile" }));
    await user.click(within(list).getByRole("button", { name: "Accept" }));
    await waitFor(() => expect(screen.queryByText("Your turn:")).not.toBeInTheDocument());
    const [first] = screen.getAllByRole("switch", { name: "Show on my profile" });
    expect(first).toBeChecked();
    await user.click(first!);
    expect(await screen.findByText("Hidden from your profile.")).toBeInTheDocument();
  });

  it("opens on the tab a notification names", async () => {
    render(<AssistsScreen to={null} start="given" />);
    expect(await screen.findByRole("list", { name: "Thank-yous you wrote" })).toBeInTheDocument();
  });

  it("declining asks first", async () => {
    const user = userEvent.setup();
    view();
    await user.click(await screen.findByRole("button", { name: "Decline" }));
    expect(screen.getByText("Decline this thank-you? This cannot be undone.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Yes, decline" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Accept" })).not.toBeInTheDocument());
  });

  it("writes to a picked person with a live length note and shows it as waiting", async () => {
    const user = userEvent.setup();
    const { container } = view("u_kwame");
    expect(await screen.findByText("Kwame Mensah")).toBeInTheDocument();
    const box = screen.getByRole("textbox", { name: /What they did/ });
    await user.type(box, "Thanks!");
    expect(screen.getByText("33 more characters needed")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Send thank-you" }));
    expect(screen.getByText(new RegExp("between 40 and 1500"))).toHaveAttribute("role", "alert");
    await user.clear(box);
    await user.type(box, TEXT);
    await user.type(screen.getByRole("textbox", { name: /Link/ }), "javascript:alert(1)");
    await user.click(screen.getByRole("button", { name: "Send thank-you" }));
    expect(screen.getByText(new RegExp("Fix the link"))).toHaveAttribute("role", "alert");
    await user.clear(screen.getByRole("textbox", { name: /Link/ }));
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Send thank-you" }));
    expect(await screen.findByText("Waiting for Kwame Mensah to answer. Nothing for you to do.")).toBeInTheDocument();
  });

  it("finds a person by name and shows the server's refusal", async () => {
    const user = userEvent.setup();
    view();
    await user.click(await screen.findByRole("tab", { name: /Write/ }));
    await user.type(await screen.findByRole("searchbox", { name: "Who helped you" }), "Lin Haoran");
    await user.click(await screen.findByRole("button", { name: "Lin Haoran" }));
    await user.type(screen.getByRole("textbox", { name: /What they did/ }), TEXT);
    await user.click(screen.getByRole("button", { name: "Send thank-you" }));
    expect(await screen.findByText("You already thanked this person recently.")).toHaveAttribute("role", "alert");
  });

  it("says why a thank-you withdrawn meanwhile disappears", async () => {
    vi.spyOn(assists, "respond").mockRejectedValue(new ApiError(404, "assist not found"));
    const user = userEvent.setup();
    view();
    await user.click(await screen.findByRole("button", { name: "Accept" }));
    expect(await screen.findByText("That thank-you was withdrawn and is no longer here.")).toBeInTheDocument();
  });

  it("corrects and withdraws while unanswered", async () => {
    const user = userEvent.setup();
    view();
    await user.click(await screen.findByRole("tab", { name: "Written" }));
    await user.click(await screen.findByRole("button", { name: "Correct" }));
    const form = await screen.findByRole("form", { name: "Correct your thank-you" });
    const box = within(form).getByRole("textbox", { name: /What they did/ });
    await user.clear(box);
    await user.type(box, TEXT);
    await user.click(within(form).getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText(TEXT)).toBeInTheDocument();
    expect(screen.getByText(/corrected/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Withdraw" }));
    await user.click(screen.getByRole("button", { name: "Yes, withdraw" }));
    expect(await screen.findByText("You withdrew this. Its words were erased.")).toBeInTheDocument();
    expect(screen.queryByText(TEXT)).not.toBeInTheDocument();
  });

  it("says when a list could not load", async () => {
    const http = await import("@/lib/api/http");
    setMockMode(false);
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: "boom" }), { status: 500 })));
    view();
    expect((await screen.findAllByRole("alert")).length).toBeGreaterThan(0);
    vi.unstubAllGlobals();
    expect(http.isMock()).toBe(false);
  });

  it("profile: shows only chosen thank-yous, with a way to write one", async () => {
    const { container } = render(<ProfileBlock userId="u_sofia" />);
    expect(await screen.findByText(/1 thank-you they chose to show/)).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "Thank them too" })).toHaveAttribute("href", "/assists?to=u_sofia");
    expect(screen.getByRole("link", { name: "Check the seal" })).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
  });

  it("verify: states the result and compares a pasted copy", async () => {
    const user = userEvent.setup();
    const { container } = render(<VerifyAssist id="as_2" />);
    expect(await screen.findByRole("heading", { name: "Unaltered" })).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
    await user.type(screen.getByRole("textbox", { name: "Compare a copy you were sent" }), "something else");
    await user.click(screen.getByRole("button", { name: "Compare" }));
    expect(await screen.findByText(/Different/)).toBeInTheDocument();
  });

  it("verify: a hidden or unknown one reads as not available", async () => {
    render(<VerifyAssist id="nope" />);
    expect(await screen.findByText(/not available/)).toBeInTheDocument();
  });

  it("only opens web addresses and DOIs", () => {
    expect(linkHref("10.1234/abc")).toBe("https://doi.org/10.1234/abc");
    expect(linkHref("doi:10.1234/abc")).toBe("https://doi.org/10.1234/abc");
    expect(linkHref("https://example.org/x")).toBe("https://example.org/x");
    for (const bad of ["javascript:alert(1)", "data:text/html,x", "//example.org", "https://a@b.org", "example"]) expect(linkHref(bad)).toBeNull();
  });
});
