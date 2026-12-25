// Chats inside Agora (config.chatEmbed): links, the open-conversation page and every state of its frame. The frame's own
// side is infra/engine-brand/static/embed.js (web/e2e/chat-embed.mock.mjs runs both in a real browser).
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { setMockChatAccount } from "@/lib/api/mock/chat";
import { chat } from "@/lib/api/chat";
import { config } from "@/lib/config";
import { agoraPath, frameBlocked } from "@/lib/chatFrame";
import { ChatList } from "@/components/ChatList";
import OpenChatPage from "@/app/(app)/chats/open/page";
import { ChatFrame, FRAME_WAIT_MS, SIGNIN_WAIT_MS, SILENT_WAIT_MS, START_WAIT_MS } from "../ChatFrame";

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a>,
}));
let search = new URLSearchParams();
const push = vi.fn();
const router = { push, replace: vi.fn() };
vi.mock("next/navigation", () => ({ usePathname: () => "/chats/open", useSearchParams: () => search, useRouter: () => router }));

const PLACE = "narrow/channel/31-bayesian-methods-ab12cd34";
const origin = () => new URL(config.chatUrl).origin;
beforeEach(() => {
  setMockMode(true); resetMock(); window.sessionStorage.clear(); push.mockClear();
  window.__AGORA_CONFIG__ = { chatEmbed: true };
  search = new URLSearchParams({ at: PLACE });
});
afterEach(() => { delete window.__AGORA_CONFIG__; setMockMode(null); vi.useRealTimers(); vi.restoreAllMocks(); });

const frameEl = () => document.querySelector<HTMLIFrameElement>("iframe#chat-frame")!;
const view = () => document.querySelector<HTMLElement>(".cframe")?.dataset.view;
/** A message as the browser would deliver it from the frame. */
function fromFrame(data: Record<string, unknown>, over: { origin?: string; source?: Window | null } = {}) {
  act(() => {
    window.dispatchEvent(new MessageEvent("message", { data: { source: "agora-chat", ...data }, origin: over.origin ?? origin(),
      source: over.source === undefined ? frameEl().contentWindow : over.source }));
  });
}
function renderFrame(over: Partial<React.ComponentProps<typeof ChatFrame>> = {}) {
  const props = { place: PLACE, title: "Chat: Bayes", userId: "12", onPlace: vi.fn(), onOpen: vi.fn(), ...over };
  const r = render(<ChatFrame {...props} />);
  const sent = vi.spyOn(frameEl().contentWindow!, "postMessage").mockImplementation(() => undefined);
  return { ...r, props, sent };
}

describe("links to a conversation", () => {
  it("open inside Agora when the setting is on", async () => {
    render(<ChatList />);
    const row = await screen.findByRole("article", { name: /Bayesian Methods/ });
    const a = within(row).getByRole("link", { name: "Open conversation: Bayesian Methods Reading Group" });
    expect(a).toHaveAttribute("href", `/chats/open?at=${encodeURIComponent(PLACE)}`);
    expect(a).not.toHaveAttribute("target");
  });
  it("open a new tab, and say so, when it is off", async () => {
    window.__AGORA_CONFIG__ = { chatEmbed: false };
    render(<ChatList />);
    const row = await screen.findByRole("article", { name: /Bayesian Methods/ });
    const a = within(row).getByRole("link", { name: /Open conversation: .* \(opens in a new tab\)/ });
    expect(a).toHaveAttribute("href", `${config.chatUrl}/#${PLACE}`);
    expect(a).toHaveAttribute("target", "_blank");
  });
});

describe("the list beside it", () => {
  it("marks the open direct chat and only that one", async () => {
    render(<ChatList current="dm:99" me="12" />);
    const row = await screen.findByRole("article", { name: /Lin Haoran/ });
    expect(row).toHaveAttribute("data-current");
    expect(document.querySelectorAll("[data-current]")).toHaveLength(1);
  });
});

describe("the page", () => {
  it("knows a direct conversation by its other member, whether or not the address lists you too", async () => {
    for (const at of ["narrow/dm/12,99-group", "narrow/dm/99-dm"]) {
      search = new URLSearchParams({ at });
      const { unmount } = render(<OpenChatPage />);
      expect(await screen.findByRole("heading", { level: 1, name: "Lin Haoran" }), at).toBeInTheDocument();
      unmount();
    }
  });
  it("names the conversation, titles the frame and offers a way in for the keyboard", async () => {
    render(<OpenChatPage />);
    expect(await screen.findByRole("heading", { level: 1, name: "Bayesian Methods Reading Group" })).toBeInTheDocument();
    await waitFor(() => expect(frameEl()).not.toBeNull());
    const f = frameEl();
    expect(f).toHaveAttribute("title", "Chat: Bayesian Methods Reading Group");
    expect(f).toHaveAttribute("src", `${config.chatUrl}/#${PLACE}`);
    expect(f.getAttribute("sandbox")).not.toMatch(/top-navigation/);
    const focus = vi.spyOn(f, "focus");
    await userEvent.click(screen.getByRole("link", { name: "Skip to the conversation" }));
    expect(focus).toHaveBeenCalled();
    expect(screen.getByRole("link", { name: /open this conversation in a new tab/ })).toHaveAttribute("target", "_blank");
    expect(screen.getByTestId("chat-privacy")).toHaveTextContent("Not end-to-end encrypted");
  });
  it("shows the set-up state instead of a frame while the chat account is not ready", async () => {
    setMockChatAccount("pending");
    render(<OpenChatPage />);
    expect(await screen.findByTestId("chat-setup")).toBeInTheDocument();
    expect(frameEl()).toBeNull();
  });
  it("shows nothing when it cannot tell whose chats these should be", async () => {
    const ready = await chat.status();
    vi.spyOn(chat, "status").mockResolvedValue({ ...ready, chat_user_id: null });
    render(<OpenChatPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not check your chat account");
    expect(frameEl()).toBeNull();
  });
  it("never frames anything when the setting is off", async () => {
    window.__AGORA_CONFIG__ = { chatEmbed: false };
    render(<OpenChatPage />);
    expect(await screen.findByRole("button", { name: "Open conversation" })).toBeInTheDocument();
    expect(frameEl()).toBeNull();
  });
  it("says when Agora itself cannot answer", async () => {
    vi.spyOn(chat, "status").mockRejectedValue(new Error("Server busy"));
    render(<OpenChatPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not open your chats: Server busy");
  });
  it("keeps the address in step with moves inside the chat and opens Agora links in Agora", async () => {
    render(<OpenChatPage />);
    await waitFor(() => expect(frameEl()).not.toBeNull());
    fromFrame({ type: "state", state: "ready", user: "12" });
    fromFrame({ type: "at", place: "#narrow/dm/44-dm" });
    expect(window.location.search).toBe(`?at=${encodeURIComponent("narrow/dm/44-dm")}`);
    fromFrame({ type: "open", path: "/profile/u_lin" });
    expect(push).toHaveBeenCalledWith("/profile/u_lin");
  });
});

describe("the frame", () => {
  it("waits hidden, then shows the member's own chat, with Agora's theme", () => {
    document.documentElement.style.colorScheme = "dark";
    const { sent } = renderFrame();
    expect(view()).toBe("loading");
    expect(frameEl()).toHaveAttribute("aria-hidden", "true");
    fromFrame({ type: "state", state: "loading" });
    expect(sent).toHaveBeenCalledWith({ source: "agora", type: "hello", scheme: "dark", tidy: true }, origin());
    fromFrame({ type: "state", state: "ready", user: "12" });
    expect(view()).toBe("shown");
    expect(frameEl()).not.toHaveAttribute("aria-hidden");
    document.documentElement.style.colorScheme = "";
  });
  it("ignores messages from other sites, other windows and unknown shapes", () => {
    const { props } = renderFrame();
    fromFrame({ type: "state", state: "ready", user: "12" }, { origin: "https://elsewhere.example" });
    fromFrame({ type: "state", state: "ready", user: "12" }, { source: window });
    fromFrame({ type: "state", state: "anything" });
    fromFrame({ type: "open", path: "https://elsewhere.example/" });
    fromFrame({ type: "open", path: "//elsewhere.example" });
    expect(view()).toBe("loading");
    expect(props.onOpen).not.toHaveBeenCalled();
    expect(agoraPath("/\\elsewhere.example")).toBeNull();
    expect(agoraPath("javascript:alert(1)")).toBeNull();
    expect(agoraPath("/groups/explore?q=x#y")).toBe("/groups/explore?q=x#y");
  });
  it("switches conversation without reloading the frame", () => {
    const { rerender, props, sent } = renderFrame();
    fromFrame({ type: "state", state: "ready", user: "12" });
    const before = frameEl();
    rerender(<ChatFrame {...props} place="narrow/dm/44-dm" />);
    expect(frameEl()).toBe(before);
    expect(frameEl().getAttribute("src")).toContain(PLACE);
    expect(sent).toHaveBeenCalledWith({ source: "agora", type: "go", place: "#narrow/dm/44-dm" }, origin());
  });
  it("never shows another member's chat: it switches the account once, then stops", () => {
    const { sent } = renderFrame();
    fromFrame({ type: "state", state: "ready", user: "99" });
    expect(view()).toBe("signin");
    expect(sent).toHaveBeenCalledWith({ source: "agora", type: "switch" }, origin());
    fromFrame({ type: "state", state: "ready", user: "99" });
    expect(screen.getByRole("alert")).toHaveTextContent("Chats are signed in as someone else");
    expect(frameEl()).toBeNull();
  });
  it("an account it cannot confirm is not shown either", () => {
    renderFrame();
    fromFrame({ type: "state", state: "ready", user: null });
    expect(screen.getByRole("alert")).toBeInTheDocument();
  });
  it("a sign-in that never comes back asks the member to sign in", () => {
    vi.useFakeTimers();
    renderFrame();
    fromFrame({ type: "state", state: "signin" });
    expect(screen.getByRole("status")).toHaveTextContent("Signing you in to your chats");
    act(() => { vi.advanceTimersByTime(SIGNIN_WAIT_MS + 10); });
    expect(screen.getByRole("alert")).toHaveTextContent("Sign in to your chats");
  });
  it("a refused frame offers the new tab, is remembered for this tab, and can be tried again", () => {
    vi.useFakeTimers();
    const { unmount } = renderFrame();
    fireEvent.load(frameEl());
    act(() => { vi.advanceTimersByTime(SILENT_WAIT_MS + 10); });
    expect(screen.getByRole("alert")).toHaveTextContent("Chats could not open here");
    const opened = vi.spyOn(window, "open").mockReturnValue(null);
    fireEvent.click(screen.getByRole("button", { name: "Open in a new tab" }));
    expect(opened).toHaveBeenCalledWith(`${config.chatUrl}/#${PLACE}`, "_blank", "noreferrer");
    unmount();
    render(<ChatFrame place={PLACE} title="Chat" userId="12" onPlace={vi.fn()} onOpen={vi.fn()} />);
    expect(screen.getByRole("alert")).toBeInTheDocument(); // no second wait
    fireEvent.click(screen.getByRole("button", { name: "Try again here" }));
    expect(view()).toBe("loading");
    expect(frameEl()).not.toBeNull();
  });
  it("a slow start is given more time, and is not taken for a refusal", () => {
    vi.useFakeTimers();
    renderFrame();
    fromFrame({ type: "state", state: "loading" });
    act(() => { vi.advanceTimersByTime(FRAME_WAIT_MS + 10); });
    expect(view()).toBe("starting");
    act(() => { vi.advanceTimersByTime(START_WAIT_MS); });
    expect(view()).toBe("failed");
    expect(frameBlocked()).toBe(false);
  });
  it("gives up when nothing answers at all", () => {
    vi.useFakeTimers();
    renderFrame();
    act(() => { vi.advanceTimersByTime(FRAME_WAIT_MS + 10); });
    expect(screen.getByRole("alert")).toBeInTheDocument();
  });
});
