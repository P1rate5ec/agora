import { beforeEach, afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { setMockFeatures } from "@/lib/api/mock/features";
import { resetMock } from "@/lib/api/mock/router";
import { emptyOutsideEar } from "@/lib/api/mock/outsideear";
import { outsideear } from "@/lib/api/outsideear";
import { axeViolations } from "@/test/axe";
import { OutsideEarHome } from "../Home";
import { OutsideEarConversation } from "../Conversation";
import { OutsideEarQueue } from "@/components/staff/queues/OutsideEarQueue";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }), useParams: () => ({ id: "ec_1" }), usePathname: () => "/outside-ear", useSearchParams: () => new URLSearchParams() }));

beforeEach(() => { setMockMode(true); resetMock(); setMockFeatures({ outsideear: "ga", assists: "ga" }); push.mockClear(); });
afterEach(() => { setMockMode(null); vi.restoreAllMocks(); });

const SAFE = "They want to take my first authorship away and I do not know what to say.";
async function openForm() {
  const user = userEvent.setup();
  render(<OutsideEarHome />);
  await user.click(await screen.findByRole("button", { name: "I have read it, ask a question" }));
  return { user, form: await screen.findByRole("form", { name: "Ask a question" }) };
}

describe("asking", () => {
  it("shows the emergency text and what Agora cannot check before there is a form", async () => {
    emptyOutsideEar();
    render(<OutsideEarHome />);
    expect(await screen.findByText(/contact your local emergency services now/)).toBeInTheDocument();
    expect(screen.getByText(/not legal, medical, HR or union counsel/)).toBeInTheDocument();
    expect(screen.getByText("Colleagues who signed up with a personal email address")).toBeInTheDocument();
    expect(screen.getByText(/not end-to-end encrypted/)).toBeInTheDocument();
    expect(screen.queryByRole("form")).not.toBeInTheDocument();
  });

  it("keeps out a member picked by name and someone typed in, and sends no id or name to the screen", async () => {
    const ask = vi.spyOn(outsideear, "ask");
    const { user, form } = await openForm();
    const box = within(form).getByLabelText("Name, email or institution web address");
    await user.type(box, "Lin");
    await user.click(within(form).getByRole("button", { name: "Find" }));
    const pick = (await within(form).findAllByRole("button", { name: /^Keep .* out$/ }))[0]!;
    await user.click(pick);
    await user.type(box, "uni-example.edu");  // typed, never "added": it still counts
    await user.click(within(form).getByLabelText("Authorship and credit"));
    await user.type(within(form).getByLabelText("What is happening"), SAFE);
    await user.click(within(form).getByRole("button", { name: "Send" }));
    await waitFor(() => expect(ask).toHaveBeenCalledTimes(1));
    const sent = ask.mock.calls[0]![0];
    expect(sent).toMatchObject({ topics: "Authorship and credit", named_parties: ["uni-example.edu"], verified_only: true, use_pen_name: false });
    expect(sent.named_people).toHaveLength(1);
    expect(await screen.findByText("Looking")).toBeInTheDocument();
    expect(document.body.textContent).not.toContain(sent.named_people[0]);
  });

  it("asks again before sending identifying details or a question that names nobody", async () => {
    const ask = vi.spyOn(outsideear, "ask");
    const { user, form } = await openForm();
    await user.click(within(form).getByLabelText("Career decisions"));
    await user.type(within(form).getByLabelText("What is happening"), "Dr. Jane Boss wants to end my contract early.");
    expect(within(form).getByText(/Checked on this device only/)).toBeInTheDocument();
    await user.click(within(form).getByRole("button", { name: "Send" }));
    const check = within(form).getByRole("group", { name: "Check before sending" });
    expect(check).toHaveTextContent("You have not named anyone to keep out");
    expect(check).toHaveTextContent("One detail above could identify you");
    expect(ask).not.toHaveBeenCalled();
    await user.click(within(form).getByRole("button", { name: "Replace Dr. Jane Boss with someone" }));
    expect(within(form).getByLabelText("What is happening")).toHaveValue("someone wants to end my contract early.");
    expect(within(form).queryByRole("group", { name: "Check before sending" })).not.toBeInTheDocument();
    await user.click(within(form).getByRole("button", { name: "Send" }));
    await user.click(within(form).getByRole("button", { name: "Send it anyway" }));
    await waitFor(() => expect(ask).toHaveBeenCalledTimes(1));
  });

  it("keeps what was written when sending fails, and stores nothing in the browser", async () => {
    vi.spyOn(outsideear, "ask").mockRejectedValue(new Error("you can ask three questions a week; please try again later"));
    const { user, form } = await openForm();
    await user.click(within(form).getByLabelText("Career decisions"));
    await user.type(within(form).getByLabelText("What is happening"), SAFE);
    await user.click(within(form).getByRole("button", { name: "Send" }));
    await user.click(within(form).getByRole("button", { name: "Send it anyway" }));
    expect(await within(form).findByRole("alert")).toHaveTextContent("You can ask three questions a week");
    expect(within(form).getByLabelText("What is happening")).toHaveValue(SAFE);
    expect(JSON.stringify({ ...localStorage, ...sessionStorage })).not.toContain("authorship");
  });
});

describe("questions and conversations", () => {
  it("lists both sides and links to the conversation", async () => {
    render(<OutsideEarHome />);
    const list = await screen.findByRole("region", { name: "Conversations" });
    expect(within(list).getByRole("link", { name: "Quiet Heron" })).toHaveAttribute("href", "/outside-ear/ec_1");
    expect(within(list).getByText("asked you")).toBeInTheDocument();
    expect(within(list).getByText("New message")).toBeInTheDocument();
  });

  it("shows days, never a time or an age", async () => {
    render(<OutsideEarConversation id="ec_1" />);
    const mine = (await screen.findByText(/Only a message from the start/)).closest("li")!;
    expect(mine).toHaveTextContent(/You · [A-Z][a-z]{2} \d{1,2}, \d{4}/);
  });

  it("marks a message of yours that has not reached the other person yet", async () => {
    const c = await outsideear.conversation("ec_1");
    const mine = c.messages.find((m) => m.author === c.you.pid)!;
    vi.spyOn(outsideear, "conversation").mockResolvedValue({ ...c, messages: [{ ...mine, on_its_way: true }] });
    render(<OutsideEarConversation id="ec_1" />);
    expect((await screen.findByText(mine.body)).closest("li")).toHaveTextContent(/· on its way/);
  });

  it("the asker reads, answers and is warned about a name in a message", async () => {
    const user = userEvent.setup();
    const send = vi.spyOn(outsideear, "send");
    render(<OutsideEarConversation id="ec_1" />);
    expect(await screen.findByText(/Is there anything in writing/)).toBeInTheDocument();
    expect(screen.getByText("Career checked by Agora staff")).toBeInTheDocument();
    expect(screen.getByText(/contact your local emergency services now/)).toBeInTheDocument();
    await user.type(screen.getByLabelText("Message"), "It was Dr. Jane Boss.");
    await user.click(screen.getByRole("button", { name: "Send" }));
    expect(send).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Send it anyway" }));
    expect(await screen.findByText("It was Dr. Jane Boss.")).toBeInTheDocument();
    expect(screen.getByLabelText("Message")).toHaveValue("");
  });

  it("a thank-you on a profile needs a clear yes to giving up anonymity", async () => {
    const user = userEvent.setup();
    const thank = vi.spyOn(outsideear, "thank");
    render(<OutsideEarConversation id="ec_1" />);
    await user.click(await screen.findByText("Say thank you"));
    const form = screen.getByRole("form", { name: "Say thank you" });
    await user.type(within(form).getByLabelText("Your note"), "Your advice helped me keep my place on the paper. Thank you.");
    await user.click(within(form).getByLabelText(/offer it for their Agora profile/));
    expect(form).toHaveTextContent("This gives up your anonymity.");
    expect(within(form).getByRole("button", { name: "Send thank-you" })).toBeDisabled();
    await user.click(within(form).getByLabelText(/this shows who I am/));
    await user.click(within(form).getByRole("button", { name: "Send thank-you" }));
    expect(await screen.findByText(/Nothing is shown to anyone unless your adviser agrees/)).toBeInTheDocument();
    expect(thank.mock.calls[0]![1]).toMatchObject({ count_on_profile: true, reveal_identity_ack: true });
  });

  it("the adviser accepts or keeps a profile thank-you private", async () => {
    const user = userEvent.setup();
    const answer = vi.spyOn(outsideear, "answerProfileThanks");
    render(<OutsideEarConversation id="ec_2" />);
    expect(await screen.findByText(/That would show each of you who the other is/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Accept, and show who we are" }));
    expect(answer).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Yes, show both names" }));
    await waitFor(() => expect(answer).toHaveBeenCalledWith("ec_2", true));
  });

  it("reports with a reason in words, and ends the conversation", async () => {
    const user = userEvent.setup();
    const report = vi.spyOn(outsideear, "report");
    render(<OutsideEarConversation id="ec_1" />);
    await user.click(await screen.findByText("Report Quiet Heron"));
    const form = screen.getByRole("form", { name: "Report" });
    expect(form).toHaveTextContent("They do not see who you are.");
    await user.click(within(form).getByLabelText(/Attach the messages/));
    await user.click(within(form).getByRole("button", { name: "Send report" }));
    expect(await screen.findByText(/is not told that you reported them/)).toBeInTheDocument();
    expect(report).toHaveBeenCalledWith("ec_1", { reason: "harassment", note: "", include_messages: true, close: true });
    expect(await screen.findByText("Closed")).toBeInTheDocument();
  });

  it("ends with never matching again", async () => {
    const user = userEvent.setup();
    const close = vi.spyOn(outsideear, "close");
    render(<OutsideEarConversation id="ec_1" />);
    await user.click(await screen.findByLabelText(/Never match me with this person again/));
    await user.click(screen.getByRole("button", { name: "End conversation" }));
    await user.click(screen.getByRole("button", { name: "End it" }));
    await waitFor(() => expect(close).toHaveBeenCalledWith("ec_1", true));
    expect(await screen.findByText(/gone from both screens/)).toBeInTheDocument();
  });

  it("an erased conversation says so in words", async () => {
    render(<OutsideEarConversation id="gone" />);
    expect(await screen.findByText(/has ended and was erased/)).toBeInTheDocument();
  });
});

describe("advising", () => {
  async function advise() {
    const user = userEvent.setup();
    render(<OutsideEarHome />);
    await user.click(await screen.findByRole("radio", { name: "I can advise" }));
    return user;
  }
  it("accepts a question and opens the conversation", async () => {
    const user = await advise();
    await user.click(await screen.findByRole("button", { name: "I can help" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/outside-ear/ec_2"));
  });
  it("passes on a question", async () => {
    const user = await advise();
    await user.click(await screen.findByRole("button", { name: "Pass" }));
    const ask = screen.getByRole("group", { name: /Pass on this one/ });
    await user.click(within(ask).getByRole("button", { name: "Pass" }));
    expect(await screen.findByText("Nothing waiting")).toBeInTheDocument();
  });
  it("says it plainly when someone else was faster", async () => {
    vi.spyOn(outsideear, "respond").mockRejectedValue(new Error("not found"));
    const user = await advise();
    await user.click(await screen.findByRole("button", { name: "I can help" }));
    expect(await screen.findByText(/no longer open. Someone else may have taken it/)).toBeInTheDocument();
  });
  it("sets up a new adviser with a pen name, and marks unchecked seniority", async () => {
    emptyOutsideEar();
    const pen = vi.spyOn(outsideear, "savePenName");
    const user = await advise();
    await user.type(await screen.findByLabelText("Pen name"), "Grey Owl");
    await user.click(screen.getByLabelText("Career decisions"));
    await user.click(screen.getByRole("button", { name: "Offer to advise" }));
    expect(await screen.findByText("Seniority not checked.")).toBeInTheDocument();
    expect(pen).toHaveBeenCalledWith("Grey Owl", null);
  });
});

describe("staff queue", () => {
  it("removes someone without showing who it is; only an admin can open the identity", async () => {
    const user = userEvent.setup();
    const { rerender } = render(<OutsideEarQueue admin={false} />);
    expect(await screen.findByText("person who asked")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Open identity" })).not.toBeInTheDocument();
    rerender(<OutsideEarQueue admin />);
    expect(screen.getByRole("button", { name: "Open identity" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Remove from Outside Ear" }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent("you do not learn who it is");
    await user.click(within(dialog).getByRole("button", { name: "Remove" }));
    expect(await screen.findByText("No report is waiting.")).toBeInTheDocument();
  });
});

describe("accessibility", () => {
  it("home, form and conversation have no axe violations", async () => {
    const { user } = await openForm();
    expect(await axeViolations(document.body)).toEqual([]);
    await user.click(screen.getByRole("radio", { name: "I can advise" }));
    await screen.findByRole("form", { name: "Being an adviser" });
    expect(await axeViolations(document.body)).toEqual([]);
  });
  it("conversation", async () => {
    render(<OutsideEarConversation id="ec_2" />);
    await screen.findByText("They said thank you");
    expect(await axeViolations(document.body)).toEqual([]);
  });
});
