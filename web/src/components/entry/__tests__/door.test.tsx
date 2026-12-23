// Joining Agora: the invite page, the sign-in page for someone without a place, accepted terms, and group links.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { axeViolations } from "@/test/axe";
import { AuthProvider } from "@/lib/auth/AuthProvider";
import { clearSession, devSession, setSession } from "@/lib/auth/session";
import { saveReturnTo, takeReturnTo } from "@/lib/auth/returnTo";
import { INVITE_TTL_MS, codeFromLocation, normaliseCode, saveInvite, savedInvite } from "@/lib/auth/invite";
import { ApiError, setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { setMockDoor } from "@/lib/api/mock/door";
import { account } from "@/lib/api";
import { admission } from "@/lib/api/admission";
import { InviteLanding } from "../InviteLanding";
import { TermsNotice } from "@/components/TermsNotice";
import SignInPage from "@/app/signin/page";

const replace = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace, push: vi.fn() }), useSearchParams: () => new URLSearchParams(), usePathname: () => "/signin" }));

const CODE = "AGORA-7K2MQ-9XW4T-B3HDR-5NVPC";
const BAD = "AGORA-00000-9XW4T-B3HDR-5NVPC";

beforeEach(() => {
  setMockMode(true);
  resetMock();
  window.localStorage.clear();
  window.sessionStorage.clear();
  window.history.replaceState(null, "", "/");
  replace.mockClear();
  clearSession();
});
afterEach(() => { setMockMode(null); clearSession(); vi.restoreAllMocks(); });

const signIn = (el = <SignInPage />) => render(<AuthProvider>{el}</AuthProvider>);

describe("invite codes", () => {
  it("reads typed, pasted and linked codes the way the server does", () => {
    expect(normaliseCode(" agora 7k2mq-9xw4t b3hdr 5nvpc ")).toBe(CODE);
    expect(normaliseCode(`https://app.example/invite#code=${CODE}`)).toBe(CODE);
    expect(normaliseCode("AGORA-OIL00-00000-00000-00000")).toBe("AGORA-01100-00000-00000-00000");
    expect(normaliseCode("AGORA-7K2MQ")).toBe("");
    expect(codeFromLocation({ hash: `#code=${CODE}`, search: "" })).toBe(CODE);
  });
  it("forgets a saved code after two days", () => {
    saveInvite(CODE, 1000);
    expect(savedInvite(1000 + INVITE_TTL_MS)).toBe(CODE);
    expect(savedInvite(1001 + INVITE_TTL_MS)).toBe("");
    expect(window.localStorage.length).toBe(0);
  });
});

describe("the invite page", () => {
  const open = (code: string) => { window.history.replaceState(null, "", `/invite#code=${code}`); return signIn(<InviteLanding />); };

  it("takes the code out of the address bar, checks it and keeps it for the sign-up", async () => {
    const { container } = open(CODE);
    const title = await screen.findByRole("heading", { name: "You are invited" });
    await waitFor(() => expect(title).toHaveFocus()); // the focus moves just after the heading is shown
    expect(window.location.href).not.toContain("7K2MQ");
    expect(savedInvite()).toBe(CODE);
    expect(screen.getByRole("link", { name: "Join Agora" })).toHaveAttribute("href", "/signin");
    expect(await axeViolations(container)).toEqual([]);
  });
  it("explains a code that does not work and lets the person try another", async () => {
    open(BAD);
    expect(await screen.findByRole("alert")).toHaveTextContent("expired or been used already");
    expect(savedInvite()).toBe("");
    const box = screen.getByLabelText("Invite code");
    await userEvent.clear(box);
    await userEvent.click(screen.getByRole("button", { name: "Use this invite" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Enter your invite code.");
    expect(box).toHaveFocus();
    await userEvent.type(box, CODE);
    await userEvent.click(screen.getByRole("button", { name: "Use this invite" }));
    expect(await screen.findByRole("heading", { name: "You are invited" })).toBeInTheDocument();
  });
  it.each([["paused", "not taking new members"], ["full", "full right now"]] as const)("says when Agora is %s", async (door, words) => {
    setMockDoor({ door });
    open(CODE);
    expect(await screen.findByRole("heading", { name: new RegExp(words) })).toBeInTheDocument();
    expect(screen.getByText(/open the link again later/)).toBeInTheDocument();
  });
  it("offers a retry when the server cannot be reached", async () => {
    const spy = vi.spyOn(admission, "checkInvite").mockRejectedValueOnce(new ApiError(0, "Could not reach Agora."));
    open(CODE);
    await userEvent.click(await screen.findByRole("button", { name: /try again|retry/i }));
    expect(await screen.findByRole("heading", { name: "You are invited" })).toBeInTheDocument();
    expect(spy).toHaveBeenCalledTimes(2);
  });
  it("tells a member they need no invite", async () => {
    setSession(devSession("u_ada"));
    open(CODE);
    expect(await screen.findByRole("heading", { name: "You are already a member" })).toBeInTheDocument();
  });
});

describe("signing in without a place", () => {
  beforeEach(() => setSession(devSession("u_ada")));

  it("asks an uninvited person for a code and offers the waitlist, not the date of birth", async () => {
    setMockDoor({ door: "invite_only" });
    const { container } = signIn();
    expect(await screen.findByRole("heading", { name: /invite-only for now/ })).toBeInTheDocument();
    expect(screen.queryByLabelText("Date of birth")).toBeNull();
    expect(screen.getByRole("link", { name: "Join the waitlist" })).toHaveAttribute("href", "/#waitlist");
    expect(screen.getByRole("button", { name: "Remove my account" })).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
  });

  it("invite, date, terms: all three travel in the one call, and the code is forgotten", async () => {
    setMockDoor({ door: "invite_only" });
    saveInvite(CODE);
    const spy = vi.spyOn(account, "confirmAge");
    const { container } = signIn();
    await userEvent.type(await screen.findByLabelText("Date of birth"), "1990-04-12");
    const box = within(screen.getByRole("checkbox").closest("label")!);
    expect(box.getByRole("link", { name: "Terms" })).toHaveAttribute("href", "/terms");
    expect(box.getByRole("link", { name: "Privacy policy" })).toHaveAttribute("href", "/privacy");
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Tick the box");
    expect(spy).not.toHaveBeenCalled();
    expect(await axeViolations(container)).toEqual([]);
    await userEvent.click(screen.getByRole("checkbox", { name: /Terms and the Privacy policy/ }));
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    await waitFor(() => expect(replace).toHaveBeenCalled());
    expect(spy).toHaveBeenCalledWith("1990-04-12", { inviteCode: CODE, termsVersion: expect.stringMatching(/^terms-/) });
    expect(savedInvite()).toBe("");
  });

  it("goes back to the code when someone else used it first", async () => {
    setMockDoor({ door: "invite_only" });
    saveInvite(BAD);
    signIn();
    await userEvent.type(await screen.findByLabelText("Date of birth"), "1990-04-12");
    await userEvent.click(screen.getByRole("checkbox"));
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByLabelText("Invite code")).toHaveFocus();
    expect(screen.getByRole("alert")).toHaveTextContent("used already");
    expect(savedInvite()).toBe("");
  });

  it.each(["paused", "full"] as const)("shows %s and keeps the invite", async (door) => {
    setMockDoor({ door });
    saveInvite(CODE);
    signIn();
    expect(await screen.findByRole("button", { name: "Try again" })).toBeInTheDocument();
    expect(screen.queryByLabelText("Date of birth")).toBeNull();
    expect(savedInvite()).toBe(CODE);
  });

  it("explains a group link without letting it in, and keeps the way back", async () => {
    setMockDoor({ door: "invite_only" });
    saveReturnTo("/join/tok.sig");
    signIn();
    expect(await screen.findByText(/a group link is not an invite to Agora/)).toBeInTheDocument();
    expect(takeReturnTo("/home")).toBe("/join/tok.sig");
  });

  it("removes the account of someone who does not want to wait", async () => {
    setMockDoor({ door: "full" });
    const del = vi.spyOn(account, "deleteAccount").mockResolvedValue({ deleted: false });
    signIn();
    await userEvent.click(await screen.findByRole("button", { name: "Remove my account" }));
    await userEvent.click(screen.getByRole("button", { name: "Yes, remove it" }));
    expect(del).toHaveBeenCalled();
    expect(await screen.findByText(/deleted in 30 days/)).toBeInTheDocument();
  });
});

describe("the sign-in page for a visitor", () => {
  it("says Agora is invite-only and where to go", async () => {
    window.history.replaceState(null, "", "/signin?mock=signedout");
    setMockDoor({ door: "invite_only" });
    saveReturnTo("/join/tok.sig");
    signIn();
    expect(await screen.findByRole("link", { name: "I have an invite" })).toHaveAttribute("href", "/invite");
    expect(screen.getByText(/a group link is not an invite to Agora/)).toBeInTheDocument();
  });
});

describe("TermsNotice", () => {
  const terms = { version: "v2", accepted_at: null, needs_acceptance: true, accepted_before: true, required: true };
  it("asks once per version and can wait", async () => {
    const accept = vi.spyOn(admission, "acceptTerms").mockRejectedValueOnce(new ApiError(0, "Could not reach Agora."))
      .mockResolvedValueOnce({ ...terms, needs_acceptance: false });
    const done = vi.fn();
    const { unmount } = render(<TermsNotice terms={terms} onAccepted={done} />);
    expect(screen.getByRole("complementary")).toHaveTextContent("new version");
    await userEvent.click(screen.getByRole("button", { name: "I accept" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Could not reach Agora.");
    await userEvent.click(screen.getByRole("button", { name: "I accept" }));
    expect(accept).toHaveBeenLastCalledWith("v2");
    await waitFor(() => expect(done).toHaveBeenCalled());
    unmount();
    const again = render(<TermsNotice terms={terms} onAccepted={done} />);
    await userEvent.click(screen.getByRole("button", { name: "Not now" }));
    again.unmount();
    render(<TermsNotice terms={terms} onAccepted={done} />);
    expect(screen.queryByRole("complementary")).toBeNull();
  });
  it("says nothing to someone who accepted", () => {
    render(<TermsNotice terms={{ ...terms, needs_acceptance: false }} onAccepted={() => undefined} />);
    expect(screen.queryByRole("complementary")).toBeNull();
  });
});
