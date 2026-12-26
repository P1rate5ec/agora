import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { mockPaidPosting } from "@/lib/api/mock/surveys";
import { payments } from "@/lib/api/payments";
import { surveys, type OwnedSurvey } from "@/lib/api/surveys";
import { SurveyManage } from "../surveys/SurveyManage";
import { AlreadyAnswered, TakeSurvey } from "../surveys/TakeSurvey";
import { AnsweredTab } from "../surveys/SurveyLists";
import { ResultsView } from "../surveys/ResultsView";
import { SurveyBuilder } from "../surveys/SurveyBuilder";
import OwnerPage from "@/app/(app)/surveys/[id]/page";
import TakePage from "@/app/(app)/surveys/[id]/take/page";
import { chooseOption } from "@/test/select";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, replace: vi.fn() }), usePathname: () => "/surveys", useSearchParams: () => new URLSearchParams(), useParams: () => ({ id: "sv_gone" }) }));
beforeEach(() => { vi.restoreAllMocks(); setMockMode(true); resetMock(); push.mockReset(); });

const poll = () => surveys.create({ audience: "group", group_id: "g_bayes", title: "Which paper next?", questions: [{ id: "q1", type: "single", text: "Pick one", options: ["A", "B"] }] });
const paid = () => surveys.create({ audience: "agora", title: "Null results", consent_text: "Anonymous; withdraw any time before it closes.", questions: [{ id: "q1", type: "single", text: "Ever?", options: ["Yes", "No"] }] });

function Manage({ first }: { first: OwnedSurvey }) {
  const [s, set] = useState(first);
  return <SurveyManage survey={s} onChange={set} />;
}

describe("A free poll, start to finish", () => {
  it("edits the draft, publishes, extends, closes after a confirmation and duplicates", async () => {
    const user = userEvent.setup();
    render(<Manage first={await poll()} />);
    await user.click(screen.getByRole("button", { name: "Edit draft" }));
    const title = screen.getByLabelText("Title");
    expect(title).toHaveValue("Which paper next?");
    await user.clear(title);
    await user.type(title, "Next paper?");
    await user.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByRole("heading", { name: "Next paper?" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Publish" }));
    await user.click(await screen.findByRole("button", { name: "Keep open 7 more days" }));
    await user.click(screen.getByRole("button", { name: "Close now" }));
    await user.click(screen.getByRole("button", { name: "Close it" }));
    expect(await screen.findByRole("button", { name: "Download summary (JSON)" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Duplicate" }));
    await vi.waitFor(() => expect(push).toHaveBeenCalledWith(expect.stringMatching(/^\/surveys\/sv_/)));
  });
});

describe("Paying by card for one survey", () => {
  it("opens the payment page, waits on the draft, and is live once the payment arrived", async () => {
    const user = userEvent.setup(), first = await paid();
    render(<Manage first={first} />);
    expect(await screen.findByRole("radio", { name: "Card" })).toBeChecked();
    await user.click(screen.getByRole("button", { name: "Pay and publish" }));
    await user.click(screen.getByRole("button", { name: /^Pay 5\.00\sCAD$/ }));
    await vi.waitFor(() => expect(push).toHaveBeenCalledWith(expect.stringMatching(/^\/payments\/practice\/fake_cs_/)));
    cleanup();
    const waiting = await surveys.get(first.id);
    render(<Manage first={waiting} />);
    expect(await screen.findByText(/Waiting for the payment of 5\.00\sCAD/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Pay and publish" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "I paid: check now" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/has not received a payment yet/);
    await payments.simulate(waiting.payment!.checkout_id, "paid");
    await user.click(screen.getByRole("button", { name: "I paid: check now" }));
    expect(await screen.findByRole("button", { name: "Close now" })).toBeInTheDocument();
    expect(screen.queryByText(/Waiting for the payment/)).toBeNull();
  });

  it("can close the payment page and keep the draft", async () => {
    const user = userEvent.setup(), first = await paid();
    await surveys.publish(first.id, "card").catch(() => undefined);
    render(<Manage first={await surveys.get(first.id)} />);
    await user.click(await screen.findByRole("button", { name: "Do not pay" }));
    await user.click(screen.getByRole("button", { name: "Close the payment page" }));
    expect(await screen.findByRole("button", { name: "Pay and publish" })).toBeEnabled();
  });
});

describe("Paid posting switched off", () => {
  it("says so and will not let anyone try to pay", async () => {
    mockPaidPosting(false);
    render(<Manage first={await paid()} />);
    expect(await screen.findByText(/Billing is not available yet/)).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Pay and publish" })).toBeDisabled();
  });

  it("warns in the builder that only a draft can be saved", async () => {
    mockPaidPosting(false);
    const user = userEvent.setup();
    render(<SurveyBuilder onCreated={vi.fn()} />);
    await chooseOption(screen.getByLabelText("Who answers"), "agora", user);
    expect(await screen.findByText(/billing is not available yet/)).toBeInTheDocument();
  });
});

describe("After answering", () => {
  it("lists answered surveys and lets the member withdraw", async () => {
    await surveys.setPrefs({ opted_in: true });
    const [first] = await surveys.available();
    await surveys.answer(first!.id, true, { q1: "Yes", q2: 3 });
    const user = userEvent.setup();
    render(<AnsweredTab onOpen={() => undefined} />);
    const list = await screen.findByRole("list", { name: "Surveys you answered" });
    await user.click(within(list).getByRole("button", { name: "Withdraw my answers" }));
    await user.click(within(list).getByRole("button", { name: "Withdraw" }));
    expect(await screen.findByRole("status")).toHaveTextContent("withdrawn and deleted");
    expect(await screen.findByText("You have not answered any surveys yet.")).toBeInTheDocument();
  });

  it("offers withdraw, reactions and comments instead of an error on a second visit", async () => {
    await surveys.setPrefs({ opted_in: true });
    const [first] = await surveys.available();
    await surveys.answer(first!.id, true, { q1: "Yes", q2: 3 });
    const user = userEvent.setup();
    render(<AlreadyAnswered id={first!.id} />);
    const like = await screen.findByRole("button", { name: "Like (0)" });
    await user.click(like);
    expect(await screen.findByRole("button", { name: "Like (1)" })).toHaveAttribute("aria-pressed", "true");
    await user.click(screen.getByRole("button", { name: "Like (1)" }));
    expect(await screen.findByRole("button", { name: "Like (0)" })).toHaveAttribute("aria-pressed", "false");
    await user.type(screen.getByLabelText("Comment"), "Useful questions.");
    await user.click(screen.getByRole("button", { name: "Post comment" }));
    const comments = await screen.findByRole("list", { name: "Comments" });
    await user.click(within(comments).getByRole("button", { name: "Delete" }));
    await user.click(within(comments).getByRole("button", { name: "Delete comment" }));
    expect(await screen.findByText("No comments yet.")).toBeInTheDocument();
  });

  it("warns about identifying details before free text", async () => {
    await surveys.setPrefs({ opted_in: true });
    const [first] = await surveys.available();
    render(<TakeSurvey survey={await surveys.take(first!.id)} />);
    expect(screen.getByText(/could identify you/)).toBeInTheDocument();
  });
});

describe("Results for screen readers", () => {
  it("gives the totals as a table and explains held-back answers", () => {
    render(<ResultsView results={{ survey_id: "s", status: "closed", min_k: 5, released: true, responses: 5, left_out: true, updates_in_batches_of: null, questions: [
      { id: "q1", type: "single", text: "Pick", answered: 5, options: [{ option: "A", count: 5 }, { option: "B", count: 0 }] },
      { id: "q2", type: "text", text: "Why?", answered: 2, answers: [], withheld: true },
    ] }} />);
    expect(screen.getByRole("table", { name: "Pick", hidden: true })).toHaveTextContent("A5");
    expect(screen.getByText(/fewer than 5 people gave them/)).toBeInTheDocument();
    expect(screen.getByText(/Some answers are left out/)).toBeInTheDocument();
  });
});

describe("The two survey pages", () => {
  it("have a heading while loading, when it fails, and when it was answered before", async () => {
    vi.spyOn(surveys, "get").mockRejectedValue(new Error("survey not found"));
    const { unmount } = render(<OwnerPage />);
    expect(await screen.findByText(/survey not found/i)).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Your survey");
    unmount();
    vi.spyOn(surveys, "take").mockRejectedValue(new Error("you already answered this survey"));
    render(<TakePage />);
    expect(await screen.findByText("You already answered this survey.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Survey");
  });
});
