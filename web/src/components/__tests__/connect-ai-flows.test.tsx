import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError, setMockMode } from "@/lib/api/http";
import { byoagent } from "@/lib/api";
import type { ConsentRequest } from "@/lib/api/byoagent";
import { byoagentMock, resetByoagentMock } from "@/lib/api/mock/byoagent";
import { notificationLink } from "@/lib/api/notifications";
import type { Notification } from "@/lib/api/notifications";
import { resetFeatures, setMockFeatures } from "@/lib/api/mock/features";
import { Consent, safeRedirect } from "../ConnectAiConsent";
import { ConnectedAiPanel } from "../connectai/ConnectedAiPanel";
import { cursorLink, vscodeLink } from "../connectai/SetupCard";
import { activityLines } from "../connectai/words";
import ConnectAiPage from "@/app/(app)/connect-ai/page";
import AccessKeysPage from "@/app/(app)/own-agent/page";

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a>,
}));

beforeEach(() => { setMockMode(true); resetByoagentMock(); resetFeatures(); });
afterEach(() => vi.restoreAllMocks());

const click = (name: string | RegExp) => userEvent.click(screen.getByRole("button", { name }));
const POST = "Post AI-labelled messages in groups that allow AI to post";
const req: ConsentRequest = {
  request_id: "r1", client_name: "Claude", client_id: "cli_1", client_kind: "dcr", client_host: null, redirect_host: "claude.ai",
  loopback: false, expires_at: "2026-12-25T23:00:00Z",
  scopes: [
    { scope: "people.search", text: "Search public profiles", default: true },
    // an app may ask for a sensitive one: it must still start unticked
    { scope: "groups.post", text: POST, default: false, sensitive: true },
  ],
  optional_scopes: [{ scope: "connections.read", text: "See who you are connected with", default: false, sensitive: true }],
};

describe("consent", () => {
  it("never pre-ticks a sensitive permission, and sends exactly what is ticked", async () => {
    const approve = vi.spyOn(byoagent, "approve");
    render(<Consent req={req} go={vi.fn()} />);
    expect(screen.getByLabelText(new RegExp(POST))).not.toBeChecked();
    expect(screen.getAllByText("Sensitive")).toHaveLength(2);
    await click("Allow");
    await waitFor(() => expect(approve).toHaveBeenCalledWith("r1", ["people.search"]));
    expect(await screen.findByRole("link", { name: "go back to it" })).toHaveAttribute("href", "about:blank#approved");
  });

  it("says an editor on this device instead of an address, and refuses other addresses", async () => {
    expect(safeRedirect("cursor://anysphere.cursor-mcp/oauth/callback?code=x")).toBe(true);
    expect(safeRedirect("http://localhost:5123/callback")).toBe(true);
    for (const bad of ["javascript:alert(1)", "data:text/html,x", "http://evil.example/cb", "http://localhost.evil.example/"]) {
      expect(safeRedirect(bad)).toBe(false);
    }
    vi.spyOn(byoagent, "approve").mockResolvedValue({ redirect_to: "javascript:alert(1)" });
    const go = vi.fn();
    render(<Consent req={{ ...req, native_app: true, redirect_host: "anysphere.cursor-mcp" }} go={go} />);
    expect(screen.getByText("an app on this device")).toBeInTheDocument();
    await click("Allow");
    expect(await screen.findByText(/will not open that address/)).toBeInTheDocument();
    expect(go).not.toHaveBeenCalled();
  });

  it("offers to disconnect one when the connection limit is reached", async () => {
    vi.spyOn(byoagent, "approve").mockRejectedValue(new ApiError(400, "Bad request", undefined,
      { error: "too_many_connections", error_description: "You have 10 connected apps already." }));
    render(<Consent req={req} go={vi.fn()} />);
    await click("Allow");
    expect(await screen.findByText("You have 10 connected apps already.")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Disconnect" })).toBeInTheDocument();
  });
});

describe("connected apps", () => {
  it("points to waiting drafts, and offers every app's steps", async () => {
    render(<ConnectAiPage />);
    expect(await screen.findByRole("link", { name: "Review" })).toHaveAttribute("href", "/approvals");
    await screen.findByDisplayValue("https://api.agora.example/mcp");
    await userEvent.click(screen.getByRole("tab", { name: "Cursor" }));
    expect(screen.getByRole("link", { name: "Add to Cursor" })).toHaveAttribute("href", cursorLink("https://api.agora.example/mcp"));
    await userEvent.click(screen.getByRole("tab", { name: "VS Code" }));
    expect(screen.getByRole("link", { name: "Add to VS Code" })).toHaveAttribute("href", vscodeLink("https://api.agora.example/mcp"));
    await userEvent.click(screen.getByRole("tab", { name: "ChatGPT" }));
    expect(screen.getByText("Add custom MCP server")).toBeInTheDocument();
  });

  it("builds install links that carry only the Agora link", () => {
    const url = "https://api.agora.example/mcp";
    expect(JSON.parse(atob(new URL(cursorLink(url)).searchParams.get("config")!))).toEqual({ url });
    expect(JSON.parse(decodeURIComponent(vscodeLink(url).split("?")[1]!))).toEqual({ name: "agora", type: "http", url });
  });

  it("changes permissions without reconnecting", async () => {
    const set = vi.spyOn(byoagent, "setPermissions");
    render(<ConnectAiPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Permissions: Claude" }));
    const save = screen.getByRole("button", { name: "Save permissions" });
    expect(save).toBeDisabled();
    await userEvent.click(screen.getByRole("checkbox", { name: /Post in chosen groups/ }));
    await userEvent.click(save);
    await waitFor(() => expect(set).toHaveBeenCalledWith("gr_1", ["people.search", "groups.read", "drafts.write", "groups.post"]));
  });

  it("gives group access by name, only where the group allows it", async () => {
    const set = vi.spyOn(byoagent, "setAgentGroups");
    render(<ConnectAiPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Groups it can use: Claude" }));
    const lab = await screen.findByRole("group", { name: "Cryo lab" });
    const circle = screen.getByRole("group", { name: "Reading circle" });
    expect(within(circle).getByRole("checkbox", { name: /Post/ })).toBeDisabled();
    expect(screen.getByRole("group", { name: "Founders only" })).toHaveTextContent("people only");
    await userEvent.click(within(lab).getByRole("checkbox", { name: "Read" }));
    expect(await screen.findByText("Saved for Cryo lab.")).toBeInTheDocument();
    await userEvent.click(within(circle).getByRole("checkbox", { name: "Draft" }));
    await waitFor(() => expect(set).toHaveBeenLastCalledWith("ag_1",
      [{ group_id: "g_1", scopes: ["read"] }, { group_id: "g_2", scopes: ["draft"] }]));
    await userEvent.click(within(lab).getByRole("checkbox", { name: "Read" }));
    await waitFor(() => expect(set).toHaveBeenLastCalledWith("ag_1", [{ group_id: "g_2", scopes: ["draft"] }]));
  });

  it("puts the box back and says why when a group change is refused", async () => {
    vi.spyOn(byoagent, "setAgentGroups").mockRejectedValue(new Error("You are not in one of these groups any more"));
    render(<ConnectAiPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Groups it can use: Claude" }));
    const box = within(await screen.findByRole("group", { name: "Cryo lab" })).getByRole("checkbox", { name: "Read" });
    await userEvent.click(box);
    expect(await screen.findByText("You are not in one of these groups any more")).toBeInTheDocument();
    expect(box).not.toBeChecked();
  });

  it("shows activity in plain words", async () => {
    render(<ConnectAiPage />);
    await userEvent.click(await screen.findByRole("button", { name: "What it did: Claude" }));
    expect(await screen.findByText("Read messages in a group")).toBeInTheDocument();
    expect(screen.getByText("1 use of Agora in the last 30 days.")).toBeInTheDocument();
    expect(activityLines([
      { id: "1", agent_id: "a", action: "call", label: "Searched people", outcome: "limited", at: "2026-12-25T00:00:00Z" },
      { id: "2", agent_id: "a", action: "tool.search_people", outcome: "ok", at: "2026-12-25T00:00:00Z" },
    ]).map((l) => l.text)).toEqual(["Searched people (stopped: too many calls)"]);
  });

  it("keeps the app and says why when disconnecting fails", async () => {
    vi.spyOn(byoagent, "disconnect").mockRejectedValue(new Error("No network"));
    render(<ConnectAiPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Disconnect" }));
    await click("Yes, disconnect");
    expect(await screen.findByText("Could not disconnect Claude: No network")).toBeInTheDocument();
  });
});

describe("group admins", () => {
  it("sees members' AI by name and removes one after a confirmation", async () => {
    setMockFeatures({ byoagent: "ga" });
    byoagentMock.setAgentGroups("ag_1", [{ group_id: "g_1", scopes: ["read", "draft"] }]);
    render(<ConnectedAiPanel groupId="g_1" />);
    expect(await screen.findByText("quiet-heron's AI. It may read, draft.")).toBeInTheDocument();
    await click("Remove");
    await click("Yes, remove");
    expect(await screen.findByText("No member has let their own AI into this group.")).toBeInTheDocument();
  });

  it("is not there while the feature is off", async () => {
    setMockFeatures({});
    const list = vi.spyOn(byoagent, "groupAgents");
    render(<ConnectedAiPanel groupId="g_1" />);
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByText("Members' connected AI")).not.toBeInTheDocument();
    expect(list).not.toHaveBeenCalled();
  });

  it("links the notifications to the right screen", () => {
    const n = (kind: string) => ({ kind, data: { group_id: "g_1" }, source: "app" }) as unknown as Notification;
    expect(notificationLink(n("byoagent.group_access"))).toBe("/chats/g_1/manage?open=ai");
    expect(notificationLink(n("byoagent.group_access_removed"))).toBe("/connect-ai");
  });
});

describe("access keys", () => {
  it("creates a key with chosen permissions, shows it once, and removes it", async () => {
    render(<AccessKeysPage />);
    const create = await screen.findByRole("button", { name: "Create key" });
    expect(create).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Name for this AI"), "My script");
    for (const box of screen.getAllByRole("checkbox")) expect(box).not.toBeChecked();
    await userEvent.click(screen.getByRole("checkbox", { name: /Search public profiles/ }));
    await userEvent.click(create);
    expect(await screen.findByDisplayValue("agt_mock_example_key_shown_once")).toBeInTheDocument();
    await click("I have saved it");
    expect(screen.queryByDisplayValue("agt_mock_example_key_shown_once")).not.toBeInTheDocument();
    await click("Remove key");
    await click("Yes, remove");
    expect(await screen.findByText("No working key.")).toBeInTheDocument();
    await click("Remove this AI");
    await click("Yes, remove");
    expect(await screen.findByText("You have no access keys.")).toBeInTheDocument();
  });

  it("leaves nothing behind when the key cannot be made", async () => {
    vi.spyOn(byoagent, "createKey").mockRejectedValue(new Error("Too many keys"));
    render(<AccessKeysPage />);
    await userEvent.type(await screen.findByLabelText("Name for this AI"), "My script");
    await userEvent.click(screen.getAllByRole("checkbox")[0]!);
    await click("Create key");
    expect(await screen.findByText("Too many keys")).toBeInTheDocument();
    expect(await screen.findByText("You have no access keys.")).toBeInTheDocument();
  });
});

describe("posting after reading other people's messages", () => {
  it("asks first by default; posting without asking takes the warning and a second step", async () => {
    byoagentMock.setPermissions("gr_1", ["groups.read", "groups.post"]);
    const set = vi.spyOn(byoagent, "setPosting");
    render(<ConnectAiPage />);
    await screen.findByRole("heading", { name: /Claude/ });
    await click("Posting after reading: Claude");
    expect(screen.getByText(/its group posts wait for your OK/)).toBeInTheDocument();
    expect(await screen.findByText(/could trick it/)).toBeInTheDocument();
    await click("Let it post without asking");
    expect(set).not.toHaveBeenCalled();
    await click("Yes, let it post");
    expect(set).toHaveBeenCalledWith("ag_1", "direct", true);
    expect(await screen.findByText(/Claude posts without asking, even right after reading/)).toBeInTheDocument();
    await click("Ask me first");
    expect(set).toHaveBeenLastCalledWith("ag_1", "ask", false);
    expect(await screen.findByText(/its group posts wait for your OK/)).toBeInTheDocument();
  });

  it("is not shown for an app that cannot post", async () => {
    render(<ConnectAiPage />);
    await screen.findByRole("heading", { name: /Claude/ });
    expect(screen.queryByRole("button", { name: "Posting after reading: Claude" })).toBeNull();
  });
});
