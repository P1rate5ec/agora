import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { bots } from "@/lib/api";
import { http, setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { resetFeatures, setMockFeatures } from "@/lib/api/mock/features";
import { GroupBots } from "@/components/bots/GroupBots";
import { BotsHome } from "@/components/bots/BotsHome";
import { BotDetail } from "@/components/bots/BotDetail";
import { BotReview } from "@/components/staff/queues/BotReview";
import { chooseOption } from "@/test/select";

const push = vi.fn();
vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a>,
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push }), useSearchParams: () => new URLSearchParams(), usePathname: () => "/bots", useParams: () => ({}),
}));

beforeEach(() => { setMockMode(true); resetMock(); setMockFeatures({ bots: "labs" }); });
afterEach(() => { setMockMode(null); resetFeatures(); vi.restoreAllMocks(); });

const row = (name: string) => screen.findByRole("listitem", { name });

describe("bots in a group", () => {
  it("adds a bot with its settings drawn from the schema", async () => {
    const user = userEvent.setup();
    render(<GroupBots groupId="g_bayes" admin />);
    const remove = within(await row("arXiv Watcher")).getByRole("button", { name: "Remove" });
    await user.click(remove);
    await user.click(within(screen.getByRole("group", { name: "Remove arXiv Watcher from this group?" })).getByRole("button", { name: "Remove" }));
    await user.click(screen.getByRole("button", { name: "Add a bot" }));
    await user.click(await screen.findByRole("button", { name: "Choose arXiv Watcher" }));
    await user.type(screen.getByLabelText("Research topics"), "soil{Enter}fungi");
    await chooseOption(screen.getByLabelText("How often"), "604800", user);
    const spy = vi.spyOn(http, "post");
    await user.click(screen.getByRole("button", { name: "Add to group" }));
    expect(spy).toHaveBeenCalledWith("/bots/groups/g_bayes", { bot_id: "b_arxiv", config: { topics: ["soil", "fungi"], interval_seconds: 604800 } });
    expect(await row("arXiv Watcher")).toHaveTextContent("Every week");
  }, 15_000);

  it("changes only what was edited", async () => {
    const user = userEvent.setup();
    render(<GroupBots groupId="g_bayes" admin />);
    await user.click(within(await row("arXiv Watcher")).getByRole("button", { name: "Settings" }));
    const topic = screen.getByLabelText("Topic to post in");
    await user.clear(topic);
    await user.type(topic, "reading");
    const spy = vi.spyOn(http, "patch");
    await user.click(screen.getByRole("button", { name: "Save settings" }));
    expect(spy).toHaveBeenCalledWith("/bots/groups/g_bayes/b_arxiv", { config: { topic: "reading" } });
  });

  it("lets a member decide whether a reading bot gets their messages; no admin controls", async () => {
    const user = userEvent.setup();
    await bots.configure("g_bayes", "b_quiz", { receive_all: true });
    const list = await bots.forGroup("g_bayes");
    vi.spyOn(bots, "forGroup").mockResolvedValue(list.map((b) => ({ ...b, can_manage: false })));
    render(<GroupBots groupId="g_bayes" admin={false} />);
    const quiz = await row("Journal Quiz");
    expect(quiz).toHaveTextContent("Third-party bot (not run by Agora)");
    expect(quiz).toHaveTextContent("Do not share anything you would not give them.");
    const share = within(quiz).getByRole("switch", { name: "Share my messages with Journal Quiz" });
    expect(share).not.toBeChecked();
    const spy = vi.spyOn(http, "post");
    await user.click(share);
    expect(spy).toHaveBeenCalledWith("/bots/groups/g_bayes/b_quiz/sharing", { allow: true });
    expect(screen.queryByRole("button", { name: "Add a bot" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Remove" })).toBeNull();
    expect(document.body.textContent).not.toMatch(/b_quiz|third_party|receive_all/);
  });
});

describe("bot developer", () => {
  it("creates a bot and shows the secret once", async () => {
    const user = userEvent.setup();
    render(<BotsHome />);
    await user.click(await screen.findByRole("button", { name: "Create a bot" }));
    await user.type(screen.getByLabelText("Bot name"), "Lab helper");
    await user.type(screen.getByLabelText("Webhook address"), "https://bots.example.org/x");
    await user.type(screen.getByLabelText("Commands (optional)"), "quiz /score");
    const spy = vi.spyOn(http, "post");
    await user.click(screen.getByRole("button", { name: "Create bot" }));
    expect(spy).toHaveBeenCalledWith("/bots", { name: "Lab helper", webhook_url: "https://bots.example.org/x", description: "", commands: ["/quiz", "/score"], is_public: false });
    expect(await screen.findByLabelText("Secret to copy")).toHaveValue("whsec_mock_1_5f2c9a");
    expect(await screen.findByRole("link", { name: "Lab helper" })).toHaveAttribute("href", "/bots/b_mine1");
  });

  async function made(isPublic: boolean) {
    return bots.register({ name: "Lab helper", webhook_url: "https://bots.example.org/x", description: "Helps", is_public: isPublic });
  }

  it("keeps the listing when another field is edited", async () => {
    const user = userEvent.setup();
    const b = await made(true);
    render(<BotDetail botId={b.id} />);
    const desc = await screen.findByLabelText("Description");
    expect(screen.getByRole("checkbox", { name: /List it in the directory/ })).toBeChecked();
    await user.type(desc, " a lot");
    const spy = vi.spyOn(http, "patch");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(spy).toHaveBeenCalledWith(`/bots/${b.id}`, expect.objectContaining({ description: "Helps a lot", is_public: true }));
  });

  it("sends a test, shows the delivery, rotates the secret and deletes", async () => {
    const user = userEvent.setup();
    const b = await made(false);
    render(<BotDetail botId={b.id} />);
    await user.click(await screen.findByRole("button", { name: "Send a test" }));
    expect(await screen.findByText(/Test: Delivered/, {}, { timeout: 6000 })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "New secret" }));
    await user.click(screen.getByRole("button", { name: "Make it" }));
    expect(await screen.findByLabelText("Secret to copy")).toHaveValue("whsec_mock_new_91ab3d");
    await user.click(screen.getByRole("button", { name: "Delete bot" }));
    await user.click(screen.getByRole("button", { name: "Delete" }));
    expect(await bots.mine()).toEqual([]);
    expect(push).toHaveBeenCalledWith("/bots");
  }, 15_000);
});

describe("staff review", () => {
  it("accepts a public bot", async () => {
    const user = userEvent.setup();
    render(<BotReview />);
    await user.click(await screen.findByRole("button", { name: "Accept Journal Quiz" }));
    const spy = vi.spyOn(http, "post");
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Accept" }));
    expect(spy).toHaveBeenCalledWith("/bots/b_quiz/review", { decision: "approved" });
    expect(await screen.findByText("Checked by Agora")).toBeInTheDocument();
  });
});
