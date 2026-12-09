import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { mockWaitlistTokens, setMockWaitlist } from "@/lib/api/mock/waitlist";
import { tokenFromLocation, waitlist } from "@/lib/api/waitlist";
import { clearSession, devSession, resetSessionStoreForTests, setSession } from "@/lib/auth/session";
import { setLang } from "@/lib/i18n";
import Index from "@/app/page";
import { Landing } from "../Landing";
import { TokenAction } from "../TokenAction";
import { WORDS } from "../wording";

const ENGINE_OR_AGE = /zulip|mastodon|\b1[38]\b|years? old|\bage\b|\bAI\b|artificial intelligence|proven|guarantee|launch(es|ing)? (on|in)/i;

async function fillForm(user: ReturnType<typeof userEvent.setup>, email = "ada@example.org") {
  await user.type(await screen.findByLabelText("E-mail address"), email);
  await user.selectOptions(screen.getByLabelText("Field of research"), "mathematics");
  await user.click(screen.getByRole("checkbox"));
}

describe("landing page and waitlist form", () => {
  beforeEach(() => { setMockMode(true); resetMock(); });
  afterEach(() => { setLang("en"); vi.unstubAllGlobals(); });

  it("explains Agora honestly and follows the copy rules", async () => {
    render(<Landing />);
    expect(screen.getByRole("heading", { level: 1, name: "Agora" })).toBeInTheDocument();
    expect(screen.getAllByText("アイデアの自由市場")[0]).toHaveAttribute("lang", "ja");
    expect(screen.getByText("The free market of ideas.")).toBeInTheDocument();
    for (const t of ["Profile", "Matching", "Connect requests", "Groups"]) expect(screen.getByText(t)).toBeInTheDocument();
    await screen.findByLabelText("E-mail address");
    expect(document.body.textContent).not.toMatch(ENGINE_OR_AGE);
    expect(screen.getByRole("link", { name: /Privacy policy/ })).toHaveAttribute("href", "/privacy");
    expect(document.querySelector("img")).toBeNull();  // no logos of institutions or anything else
  });

  it("French words follow the copy rules too", async () => {
    for (const w of Object.values(WORDS)) expect(JSON.stringify(w)).not.toMatch(ENGINE_OR_AGE);
    act(() => setLang("fr"));
    render(<Landing />);
    expect(await screen.findByLabelText("Adresse courriel")).toBeInTheDocument();
    expect(screen.getByText("Le libre marché des idées.")).toBeInTheDocument();
  });

  it("joins: consent text from the API, success announced and focused", async () => {
    const join = vi.spyOn(waitlist, "join");
    const user = userEvent.setup();
    render(<Landing />);
    await fillForm(user, "  Ada@Example.org ");
    expect(screen.getByRole("checkbox", { name: /may e-mail me at this address about Agora/ })).toBeChecked();
    await user.click(screen.getByRole("button", { name: "Join the waitlist" }));
    const heading = await screen.findByRole("heading", { name: "Check your inbox" });
    expect(heading).toHaveFocus();
    expect(screen.getAllByRole("status").some((s) => s.textContent?.includes("Check your inbox"))).toBe(true);
    expect(join).toHaveBeenCalledWith({ email: "Ada@Example.org", field: "mathematics", consent: true,
      consent_version: "waitlist-2026-12-09", lang: "en" });
  });

  it("validates before sending and points at the field", async () => {
    const join = vi.spyOn(waitlist, "join");
    const user = userEvent.setup();
    render(<Landing />);
    await user.click(await screen.findByRole("button", { name: "Join the waitlist" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Enter your e-mail address.");
    expect(screen.getByLabelText("E-mail address")).toHaveFocus();
    await user.type(screen.getByLabelText("E-mail address"), "ada@example.org");
    await user.selectOptions(screen.getByLabelText("Field of research"), "other");
    await user.click(screen.getByRole("button", { name: "Join the waitlist" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Describe your field in a few words.");
    expect(screen.getByLabelText("Your field, in a few words")).toHaveAttribute("maxlength", "60");
    await user.type(screen.getByLabelText("Your field, in a few words"), "History of science");
    await user.click(screen.getByRole("button", { name: "Join the waitlist" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Tick the box");
    expect(screen.getByRole("checkbox")).toHaveFocus();
    expect(screen.getByRole("checkbox")).toHaveAttribute("aria-invalid", "true");
    expect(join).not.toHaveBeenCalled();
  });

  it("shows a server error and lets the visitor retry", async () => {
    setMockWaitlist({ fail: 1 });
    const user = userEvent.setup();
    render(<Landing />);
    await fillForm(user);
    await user.click(screen.getByRole("button", { name: "Join the waitlist" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("problem on its side");
    await user.click(screen.getByRole("button", { name: "Join the waitlist" }));
    expect(await screen.findByRole("heading", { name: "Check your inbox" })).toBeInTheDocument();
  });

  it("says when the waitlist is closed, and when it could not load (with retry)", async () => {
    setMockWaitlist({ open: false });
    const { unmount } = render(<Landing />);
    expect(await screen.findByRole("heading", { name: "The waitlist is not open yet" })).toBeInTheDocument();
    expect(screen.queryByLabelText("E-mail address")).toBeNull();
    unmount();
    setMockWaitlist({ open: true });
    const status = vi.spyOn(waitlist, "status").mockRejectedValueOnce(new Error("Could not reach Agora."));
    const user = userEvent.setup();
    render(<Landing />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not load the waitlist.");
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByLabelText("E-mail address")).toBeInTheDocument();
    expect(status).toHaveBeenCalledTimes(2);
  });

  it("a closed answer after the page loaded switches to the closed state", async () => {
    const user = userEvent.setup();
    render(<Landing />);
    await fillForm(user);
    setMockWaitlist({ open: false });
    await user.click(screen.getByRole("button", { name: "Join the waitlist" }));
    expect(await screen.findByRole("heading", { name: "The waitlist is not open yet" })).toBeInTheDocument();
  });
});

describe("root page", () => {
  beforeEach(() => { setMockMode(true); resetMock(); resetSessionStoreForTests(); });
  afterEach(() => { clearSession(); vi.unstubAllGlobals(); });

  it("shows the landing page to signed-out visitors", async () => {
    vi.stubGlobal("location", { ...window.location, search: "", replace: vi.fn() });
    render(<Index />);
    expect(await screen.findByRole("heading", { level: 1, name: "Agora" })).toBeInTheDocument();
  });

  it("sends signed-in members to /home", async () => {
    setSession(devSession("u_ada"));
    const replace = vi.fn();
    vi.stubGlobal("location", { ...window.location, search: "", replace });
    render(<Index />);
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/home"));
    expect(screen.queryByRole("heading", { level: 1 })).toBeNull();
  });
});

describe("confirm and unsubscribe pages", () => {
  beforeEach(() => { setMockMode(true); resetMock(); });
  afterEach(() => { vi.unstubAllGlobals(); window.history.replaceState(null, "", "/"); });

  async function joined(): Promise<{ confirm: string; unsubscribe: string }> {
    await waitlist.join({ email: "ada@example.org", field: "mathematics", consent: true,
      consent_version: "waitlist-2026-12-09", lang: "en" });
    return mockWaitlistTokens()[0]!;
  }

  it("reads the token from the fragment, clears it, and confirms only on a press", async () => {
    const t = await joined();
    const confirm = vi.spyOn(waitlist, "confirm");
    window.history.replaceState(null, "", `/waitlist/confirm#token=${t.confirm}`);
    const user = userEvent.setup();
    render(<TokenAction kind="confirm" />);
    const button = await screen.findByRole("button", { name: "Confirm my place" });
    expect(window.location.hash).toBe("");
    expect(confirm).not.toHaveBeenCalled();
    await user.click(button);
    expect(await screen.findByText(/You are on the waitlist/)).toHaveFocus();
    expect(confirm).toHaveBeenCalledWith(t.confirm);
  });

  it("an invalid link shows the error and can be retried", async () => {
    window.history.replaceState(null, "", "/waitlist/confirm#token=nope");
    const user = userEvent.setup();
    render(<TokenAction kind="confirm" />);
    await user.click(await screen.findByRole("button", { name: "Confirm my place" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("not valid or has expired");
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("unsubscribes without signing in", async () => {
    const t = await joined();
    window.history.replaceState(null, "", `/waitlist/unsubscribe#token=${t.unsubscribe}`);
    const user = userEvent.setup();
    render(<TokenAction kind="unsubscribe" />);
    await user.click(await screen.findByRole("button", { name: "Delete my address" }));
    expect(await screen.findByText(/Your address is deleted/)).toBeInTheDocument();
  });

  it("a link without a token says so", async () => {
    window.history.replaceState(null, "", "/waitlist/unsubscribe");
    render(<TokenAction kind="unsubscribe" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("This link is incomplete");
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("token parsing prefers the fragment and refuses odd characters", () => {
    expect(tokenFromLocation({ hash: "#token=abc.DEF_-1", search: "?token=zzz" })).toBe("abc.DEF_-1");
    expect(tokenFromLocation({ hash: "", search: "?token=q1" })).toBe("q1");
    expect(tokenFromLocation({ hash: "#token=<script>", search: "" })).toBe("");
  });
});

describe("wire format", () => {
  beforeEach(() => setMockMode(false));
  afterEach(() => { setMockMode(null); vi.unstubAllGlobals(); });
  it("posts to the public waitlist routes with the token in the body", async () => {
    const f = vi.fn<(u: string, i?: RequestInit) => Promise<Response>>(async () => new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", f);
    await waitlist.confirm("tok1");
    await waitlist.unsubscribe("tok2");
    expect(f.mock.calls[0]![0]).toMatch(/\/v1\/waitlist\/confirm$/);
    expect(JSON.parse(String(f.mock.calls[0]![1]!.body))).toEqual({ token: "tok1" });
    expect(f.mock.calls[1]![0]).toMatch(/\/v1\/waitlist\/unsubscribe$/);
    expect(f.mock.calls[1]![1]!.method).toBe("POST");
  });
});
