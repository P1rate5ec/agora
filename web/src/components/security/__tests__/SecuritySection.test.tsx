import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError, setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { security, type SecurityOverview, type SignOutEverywhere } from "@/lib/api/security";
import { setupDestination, SecuritySection } from "../SecuritySection";
import { SignoutResult } from "../SignoutResult";
import { devSession, getSession, setSession } from "@/lib/auth/session";

const replace = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace }), usePathname: () => "/settings", useSearchParams: () => new URLSearchParams() }));
beforeEach(() => { setMockMode(true); resetMock(); });

describe("security api (mock)", () => {
  it("returns overview, sessions and setup links with kc_action names", async () => {
    const o = await security.overview();
    expect(o.two_factor).toBe(true);
    expect(o.recovery_codes_left).toBe(3);
    expect(o.checkup.find((i) => i.key === "passkey")?.done).toBe(false);
    expect((await security.sessions()).some((s) => s.current)).toBe(true);
    expect((await security.setup("recovery-codes")).action).toBe("CONFIGURE_RECOVERY_AUTHN_CODES");
    expect((await security.setup("passkey")).action).toBe("webauthn-register-passwordless");
    expect(JSON.stringify(await security.sessions())).not.toMatch(/ip/i);
  });

  it("keeps mock setup local", async () => {
    expect(await setupDestination("totp")).toEqual({ url: "/settings?security=updated#security", local: true });
  });
});

describe("Google", () => {
  const row = async () => within((await screen.findByText("Google")).closest("li")!);
  const answer = async (o: Partial<SecurityOverview>) => {
    const now = await security.overview();
    vi.spyOn(security, "overview").mockResolvedValue({ ...now, ...o });
  };
  afterEach(() => {
    vi.restoreAllMocks();
    delete window.__AGORA_CONFIG__;
    window.history.replaceState({}, "", "/settings");
  });

  it("is not mentioned while the server has no Google sign-in", async () => {
    render(<SecuritySection />);
    await screen.findByText("Authenticator app");
    expect(screen.queryByText("Google")).toBeNull();
  });

  it("connects, shows which account, and disconnects after asking", async () => {
    window.__AGORA_CONFIG__ = { googleSignin: true };
    render(<SecuritySection />);
    await userEvent.click((await row()).getByRole("button", { name: "Connect" }));
    expect(await screen.findByText("Connected: ada.lovelace@example.com")).toBeInTheDocument();
    await userEvent.click((await row()).getByRole("button", { name: "Disconnect" }));
    expect((await security.overview()).google).toBe(true);
    await userEvent.click((await row()).getByRole("button", { name: "Disconnect" }));
    expect(await screen.findByText("Not connected")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Google is disconnected");
  });

  it("keeps the only way in, and stays visible after Google is switched off", async () => {
    await answer({ google: true, google_account: "a@example.com", password: false, passkeys: 0 });
    render(<SecuritySection />);
    expect((await row()).getByText("Set a password to disconnect it")).toBeInTheDocument();
    expect((await row()).queryByRole("button")).toBeNull();
  });

  it("asks for a fresh sign-in when the server wants one", async () => {
    await answer({ google: true, google_account: null });
    vi.spyOn(security, "disconnectGoogle").mockRejectedValue(new ApiError(401, "Sign in again", { code: "reauth_required" }));
    render(<SecuritySection />);
    await userEvent.click((await row()).getByRole("button", { name: "Disconnect" }));
    await userEvent.click((await row()).getByRole("button", { name: "Disconnect" }));
    expect(await screen.findByRole("button", { name: "Sign in again" })).toBeInTheDocument();
  });

  it.each([[true, "Google is connected"], [false, "Google was not connected"]])("says how connecting ended (%s)", async (google, text) => {
    window.__AGORA_CONFIG__ = { googleSignin: true };
    window.history.replaceState({}, "", "/settings?security=google");
    await answer({ google });
    render(<SecuritySection />);
    await screen.findByText("Google");
    expect(screen.getByRole(google ? "status" : "alert")).toHaveTextContent(text);
  });
});

describe("SecuritySection", () => {
  it("shows status rows, explains recovery codes and the checkup", async () => {
    const { container } = render(<SecuritySection />);
    expect(container.querySelector("section#security.card")).not.toBeNull();
    const methods = await screen.findByRole("list", { name: "Sign-in methods" });
    expect(within(methods).getByText("Authenticator app")).toBeInTheDocument();
    expect(within(methods).getByText(/Only 3 left/)).toBeInTheDocument();
    expect(within(methods).getByRole("button", { name: "Regenerate" })).toBeEnabled();
    expect(screen.getByText(/about 10 one-time codes/)).toBeInTheDocument();
    expect(screen.getByText(/Each code works once/)).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Security checkup" })).toHaveTextContent("Add a passkey");
    expect(document.body.textContent).not.toMatch(/Keycloak|Zulip|Mastodon|Jitsi/);
  });

  it("regenerates recovery codes in mock mode", async () => {
    render(<SecuritySection />);
    await userEvent.click(await screen.findByRole("button", { name: "Regenerate" }));
    await waitFor(() => expect(screen.getByText("10 codes left")).toBeInTheDocument());
  });

  it("signs out one device, then everywhere after confirming", async () => {
    render(<SecuritySection />);
    const list = await screen.findByRole("list", { name: "Signed-in devices" });
    expect(within(list).getByText("This device")).toBeInTheDocument();
    expect(within(list).queryByRole("button", { name: /Sign out Agora on the web · Chat/ })).toBeNull();
    await userEvent.click(within(list).getByRole("button", { name: "Sign out Agora app" }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Signed out of Agora app."));
    expect(await security.sessions()).toHaveLength(2);
    await userEvent.click(screen.getByRole("button", { name: "Sign out everywhere" }));
    const ask = screen.getByRole("group", { name: /every device/ });
    await userEvent.click(within(ask).getByRole("button", { name: "Sign out everywhere" }));
    expect(await security.sessions()).toHaveLength(0);
  });

  it("sign out everywhere also ends the session on this device and goes to sign-in", async () => {
    setSession(devSession("u_ada"));
    replace.mockReset();
    render(<SecuritySection />);
    await userEvent.click(await screen.findByRole("button", { name: "Sign out everywhere" }));
    const ask = screen.getByRole("group", { name: /every device/ });
    await userEvent.click(within(ask).getByRole("button", { name: "Sign out everywhere" }));
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/signin"));
    expect(getSession()).toBeNull();
  });

  async function signOutEverywhere(answer: Partial<SignOutEverywhere>) {
    vi.spyOn(security, "signOutEverywhere").mockResolvedValue({
      ended: 1, sign_in: "queued", revoked: { ai_connections: 0, agent_tokens: 0, push_devices: 0 }, chat: "queued",
      feed: "queued", message: "Signed out everywhere. Sign in again to keep using Agora.", still_open: [], complete: true, ...answer });
    setSession(devSession("u_ada"));
    const view = render(<SecuritySection />);
    await userEvent.click(await screen.findByRole("button", { name: "Sign out everywhere" }));
    await userEvent.click(within(screen.getByRole("group", { name: /every device/ })).getByRole("button", { name: "Sign out everywhere" }));
    await waitFor(() => expect(getSession()).toBeNull());
    expect(document.body.textContent).not.toContain("Signed out everywhere."); // no claim before the real answer is shown
    view.unmount();
    vi.restoreAllMocks();
    return render(<SignoutResult />);
  }

  it("tells the member what is still open after signing out everywhere, once", async () => {
    const view = await signOutEverywhere({ chat: "not_configured", complete: false, message: "Not everything could be ended yet:",
      still_open: ["Chat on a device that is already signed in may keep working."] });
    const box = await screen.findByRole("status");
    expect(box).toHaveTextContent("Not everything could be ended yet:");
    expect(within(box).getByRole("list", { name: "Not signed out yet" })).toHaveTextContent("Chat on a device that is already signed in may keep working.");
    expect(box).not.toHaveTextContent("Signed out everywhere.");
    await waitFor(() => expect(box).toHaveFocus());
    view.unmount();
    render(<SignoutResult />);
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("says everything ended only when the answer says so", async () => {
    await signOutEverywhere({});
    expect(await screen.findByRole("status")).toHaveTextContent("Signed out everywhere. Sign in again to keep using Agora.");
    expect(screen.queryByRole("list")).toBeNull();
  });

  it("keeps the member signed in and says so when signing out everywhere fails", async () => {
    vi.spyOn(security, "signOutEverywhere").mockRejectedValue(new Error("Try again in a minute."));
    setSession(devSession("u_ada"));
    replace.mockReset();
    render(<SecuritySection />);
    await userEvent.click(await screen.findByRole("button", { name: "Sign out everywhere" }));
    await userEvent.click(within(screen.getByRole("group", { name: /every device/ })).getByRole("button", { name: "Sign out everywhere" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Try again in a minute.");
    expect(getSession()).not.toBeNull();
    expect(replace).not.toHaveBeenCalled();
    vi.restoreAllMocks();
  });

  it("lists recent sign-ins by device kind only, and offers a retry when they cannot be loaded", async () => {
    const view = render(<SecuritySection />);
    const list = await screen.findByRole("list", { name: "Recent sign-ins" });
    expect(within(list).getByText("Firefox on Linux")).toBeInTheDocument();
    expect(list.textContent).not.toMatch(/\d+\.\d+\.\d+\.\d+/);
    view.unmount();
    vi.spyOn(security, "knownDevices").mockRejectedValue(new Error("down"));
    render(<SecuritySection />);
    expect(await screen.findByText(/Could not load your recent sign-ins/)).toBeInTheDocument();
    expect(await screen.findByRole("list", { name: "Sign-in methods" })).toBeInTheDocument();
    vi.restoreAllMocks();
  });
});
