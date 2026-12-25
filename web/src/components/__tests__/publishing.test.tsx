import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError, setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { publishing } from "@/lib/api/publishing";
import { chooseOption } from "@/test/select";
import PublishingPage from "@/app/(app)/publishing/page";
import ManuscriptPage from "@/app/(app)/publishing/[id]/page";
import ReviewInvitationPage from "@/app/(app)/publishing/reviews/[id]/page";
import JournalRoute from "@/app/(app)/publishing/journals/[id]/page";
import EditorDeskPage from "@/app/(app)/publishing/journals/[id]/papers/[sid]/page";
import { PublicPaperView } from "../publishing/PublicPaperView";
import { MOCK_PAPER } from "../publishing/mockPaper";
import { Reader } from "../publishing/Reader";

/** A tiny router: `replace` and `push` change the query the screens read. */
const nav = vi.hoisted(() => ({ query: "", params: {} as Record<string, string>, pushed: [] as string[], subs: new Set<() => void>() }));
vi.mock("next/navigation", async () => {
  const { useSyncExternalStore } = await import("react");
  const goto = (url: string) => { nav.query = url.split("?")[1] ?? ""; nav.subs.forEach((f) => f()); };
  const router = { replace: goto, push: (url: string) => { nav.pushed.push(url); } };
  return {
    useRouter: () => router, usePathname: () => "/publishing", useParams: () => nav.params,
    useSearchParams: () => new URLSearchParams(useSyncExternalStore((f) => { nav.subs.add(f); return () => nav.subs.delete(f); }, () => nav.query, () => nav.query)),
  };
});
const open = (Page: () => React.ReactNode, params: Record<string, string> = {}, query = "") => {
  nav.params = params;
  nav.query = query;
  return { user: userEvent.setup(), ...render(<Page />) };
};
const button = (name: string | RegExp) => screen.findByRole("button", { name });
beforeEach(() => { vi.restoreAllMocks(); setMockMode(true); resetMock(); nav.pushed = []; sessionStorage.clear(); });

describe("The list", () => {
  it("shows whose turn it is and starts a manuscript without asking for an id", async () => {
    const { user } = open(PublishingPage);
    const list = await screen.findByRole("list", { name: "Manuscripts" });
    expect(within(list).getByText("Waiting for you to confirm")).toBeInTheDocument();
    await user.click(await button("New manuscript"));
    await user.type(await screen.findByLabelText("Working title"), "Tides and moods");
    const group = screen.getByRole("combobox", { name: "Group" });
    await waitFor(() => expect(group).toHaveTextContent("Choose a group"));
    await chooseOption(group, "g_bayes", user);
    await user.click(await button("Create"));
    await waitFor(() => expect(nav.pushed[0]).toMatch(/^\/publishing\/ms_/));
  });

  it("hides the journals tab while journals are switched off", async () => {
    vi.spyOn(publishing, "journals").mockRejectedValue(new ApiError(404, "not found"));
    open(PublishingPage);
    await screen.findByRole("list", { name: "Manuscripts" });
    await waitFor(() => expect(screen.queryByRole("tab", { name: "Journals" })).toBeNull());
  });
});

describe("A manuscript", () => {
  it("saves a new version, shows what changed and goes on to the authors", async () => {
    const { user } = open(ManuscriptPage, { id: "ms_draft" });
    const text = await screen.findByRole("textbox", { name: "Text" });
    expect(await button("Save as a new version")).toBeDisabled();
    await user.type(text, "\nA second line.");
    await user.click(await button("Save as a new version"));
    await user.click(await button(/What changed\s*in version 2/));
    const diff = await screen.findByRole("list", { name: "Changes from version 1 to 2" });
    expect(within(diff).getByText("A second line.")).toBeInTheDocument();
    expect(await screen.findByText(/add a short abstract/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /ask the authors/ })).toBeNull();
    await user.click(await button("Add the abstract"));
    expect(screen.getByRole("tab", { name: "Details" })).toHaveAttribute("aria-selected", "true");
  });

  it("brings unsaved text back after the page is closed", async () => {
    const first = open(ManuscriptPage, { id: "ms_draft" });
    await first.user.type(await screen.findByRole("textbox", { name: "Text" }), " Kept.");
    first.unmount();
    open(ManuscriptPage, { id: "ms_draft" });
    expect(await screen.findByText(/unsaved text from earlier is back/)).toBeInTheDocument();
    expect((screen.getByRole("textbox", { name: "Text" }) as HTMLTextAreaElement).value).toMatch(/ Kept\.$/);
  });

  it("edits the author list by name and order", async () => {
    const save = vi.spyOn(publishing, "setAuthors");
    const { user } = open(ManuscriptPage, { id: "ms_ready" }, "tab=authors");
    await user.click(await button("Edit"));
    await user.click(await button("Up: Ada Okafor"));
    expect(screen.getByText("Ada Okafor is now number 1")).toBeInTheDocument();
    await user.click(await button("Save the list"));
    await waitFor(() => expect(save).toHaveBeenCalled());
    expect(save.mock.calls[0]![1].map((a) => a.user_id)).toEqual(["u_ada", "u_kwame"]);
  });

  it("asks this author to confirm, then asks again before anything becomes public", async () => {
    const post = vi.spyOn(publishing, "post");
    const { user } = open(ManuscriptPage, { id: "ms_ready" });
    expect(await screen.findByText(/Waiting for you to confirm/)).toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "Post in public" })).toBeNull();
    await user.click(await button("I agree with version 1"));
    await user.click(await button("Post it in public"));
    expect(post).not.toHaveBeenCalled();
    expect(screen.getByText(/never removed/)).toBeInTheDocument();
    await user.click(await button("Yes, post it"));
    expect(await screen.findByText(/It is public/)).toBeInTheDocument();
    expect(screen.getByText("Review").closest("li")).toHaveAttribute("aria-current", "step");
  });

  it("prepares files for an archive Agora cannot post to and takes the identifier back", async () => {
    const { user } = open(ManuscriptPage, { id: "ms_ready" });
    await user.click(await button("I agree with version 1"));
    await user.click(await screen.findByRole("radio", { name: /arXiv/ }));
    await user.click(await button("Prepare the files for arXiv"));
    await user.type(await screen.findByLabelText("arXiv identifier"), "2701.01234");
    await user.click(await button("It is posted"));
    expect(await screen.findByText(/It is public/)).toBeInTheDocument();
  });

  it("explains a failed deposit and offers to go on", async () => {
    const m = await publishing.get("ms_ready");
    vi.spyOn(publishing, "get").mockResolvedValue({ ...m, can: [], deposits: [{ id: "d1", manuscript_id: m.id, version_id: m.versions.at(-1)!.id, target: "zenodo", target_name: "Zenodo", status: "failed", doi: null,
      is_test: false, error: "the archive is busy", package: null, created_at: m.versions[0]!.created_at, statement: "" }] });
    const post = vi.spyOn(publishing, "post").mockRejectedValue(new ApiError(503, "still busy"));
    const { user } = open(ManuscriptPage, { id: "ms_ready" });
    expect(await screen.findByRole("alert")).toHaveTextContent("Posting to Zenodo did not work: The archive is busy.");
    await user.click(await button("Try again"));
    expect(post).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Still busy."));
  });

  it("says plainly when the manuscript is not theirs to see", async () => {
    open(ManuscriptPage, { id: "nope" });
    expect(await screen.findByText(/does not exist, or you are neither in its group/)).toBeInTheDocument();
  });
});

describe("Reviews for the authors", () => {
  it("shows an anonymous review by its alias, takes an answer and invites by name", async () => {
    const { user } = open(ManuscriptPage, { id: "ms_review" }, "tab=reviews");
    const card = await screen.findByRole("article", { name: "Reviewer 1" });
    await user.click(within(card).getByRole("button", { name: /Answer\s*Reviewer 1/ }));
    await user.type(screen.getByLabelText("Your answer"), "Thank you, error bars added.");
    await user.click(await button("Send the answer"));
    expect(await within(await screen.findByRole("article", { name: "Reviewer 1" })).findByText("Thank you, error bars added.")).toBeInTheDocument();
    expect(screen.getByText(/does not say who answered/)).toBeInTheDocument();
    await user.click(await button(/Invite\s*Mira Castell/));
    const asked = await screen.findByRole("region", { name: "People you invited" });
    expect(await within(asked).findByText("Mira Castell")).toBeInTheDocument();
  });
});

describe("The reviewer", () => {
  it("accepts anonymously, gets the paper and sends a review that asks first", async () => {
    const respond = vi.spyOn(publishing, "respond"), submit = vi.spyOn(publishing, "submitReview");
    const { user } = open(ReviewInvitationPage, { id: "inv_new" });
    await user.click(await screen.findByRole("radio", { name: /Stay anonymous/ }));
    expect(screen.getByText(/The person who invited you knows they asked you/)).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Paper" })).toBeNull();
    await user.click(await button("Yes, I will review it"));
    expect(respond).toHaveBeenCalledWith("inv_new", true, true);
    expect(await screen.findByRole("region", { name: "Paper" })).toHaveTextContent("reaction-diffusion");
    expect(await button("Send the review")).toBeDisabled();
    await user.type(screen.getByLabelText("Summary"), "Sound.");
    await user.click(screen.getByLabelText("Small changes needed"));
    await user.click(await button("Send the review"));
    expect(screen.getByText(/Send your review anonymously\? You cannot change it/)).toBeInTheDocument();
    await user.click(await button("Send it"));
    expect(await screen.findByText(/Your review is with the authors/)).toBeInTheDocument();
    expect(submit).toHaveBeenCalledWith("inv_new", expect.objectContaining({ summary: "Sound.", recommendation: "minor" }), false, false);
  });

  it("saves the draft by itself and says so when that fails", async () => {
    const { user } = open(ReviewInvitationPage, { id: "inv_open" });
    const box = await screen.findByLabelText("Strengths");
    await user.type(box, "Clear");
    expect(await screen.findByText("Draft saved", {}, { timeout: 3000 })).toBeInTheDocument();
    expect((await publishing.invitation("inv_open")).draft?.strengths).toBe("Clear");
    vi.spyOn(publishing, "saveDraft").mockRejectedValue(new Error("offline"));
    await user.type(box, "!");
    expect(await screen.findByText(/could not be saved/, {}, { timeout: 3000 })).toBeInTheDocument();
  });
});

describe("Journals", () => {
  it("lets an invited member join the board", async () => {
    const { user } = open(JournalRoute, { id: "jn_new" });
    await user.click(await button("Yes, I will serve"));
    expect(await screen.findByRole("tab", { name: "Editors" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Your invitation" })).toBeNull();
  });

  it("lets the editor in chief change a rule", async () => {
    const { user } = open(JournalRoute, { id: "jn_ocean" });
    await user.click(await screen.findByRole("tab", { name: "Rules" }));
    await user.click(await button("Edit: Ethics"));
    const box = screen.getByLabelText("Ethics", { selector: "textarea" });
    await user.clear(box);
    await user.type(box, "Name the board that approved it.");
    await user.click(await button("Save"));
    expect(await screen.findByText("Name the board that approved it.")).toBeInTheDocument();
  });

  it("takes a decision only with reasons, then publishes once", async () => {
    const { user } = open(EditorDeskPage, { id: "jn_ocean", sid: "sub_1" });
    await user.click(await screen.findByRole("radio", { name: /Accept/ }));
    expect(await button("Send the decision")).toBeDisabled();
    await user.type(screen.getByLabelText("Reasons, for the authors"), "Careful work with a clear and useful message.");
    await user.click(await button("Send the decision"));
    await user.click(await button("Send it"));
    await user.click(await button("Publish the article"));
    await user.click(await button("Publish"));
    expect(await screen.findByText("Published in this journal.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Publish the article" })).toBeNull();
  });

  it("keeps a paper hidden from an editor who is too close to it", async () => {
    vi.spyOn(publishing, "desk").mockRejectedValue(new ApiError(403, "you must recuse yourself: you are too close to this paper to take part"));
    open(EditorDeskPage, { id: "jn_ocean", sid: "sub_1" });
    expect(await screen.findByText("Leave this one to your colleagues")).toBeInTheDocument();
  });
});

describe("What the public sees", () => {
  it("never links a test identifier, and links a real one", () => {
    const { rerender } = render(<PublicPaperView p={MOCK_PAPER} />);
    expect(screen.queryAllByRole("link").filter((a) => a.getAttribute("href")!.includes("doi.org"))).toEqual([]);
    expect(screen.getAllByText(/test identifier, it leads nowhere/).length).toBeGreaterThan(0);
    rerender(<PublicPaperView p={{ ...MOCK_PAPER, doi: "10.5281/zenodo.1", is_test: false }} />);
    expect(screen.getByRole("link", { name: "10.5281/zenodo.1" })).toHaveAttribute("href", "https://doi.org/10.5281/zenodo.1");
  });

  it("keeps the reason of a withdrawn paper and cannot be broken by its text", () => {
    const { container } = render(<PublicPaperView p={{ ...MOCK_PAPER, title: "</script><img src=x onerror=alert(1)>", withdrawn: true, withdrawn_reason: "The data was wrong.", content: null }} />);
    expect(screen.getByText("The data was wrong.")).toBeInTheDocument();
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("script")!.innerHTML).not.toContain("</script>");
  });

  it("reads markdown without ever making HTML or unsafe links from it", () => {
    act(() => { render(<Reader format="markdown" content={"# Title\n\n<img src=x onerror=alert(1)> **bold** [ok](https://example.org/a) [bad](javascript:alert(1))\n\n- one\n- two"} />); });
    const box = screen.getByRole("region", { name: "Text" });
    expect(box.querySelector("img")).toBeNull();
    expect(box).toHaveTextContent("<img src=x onerror=alert(1)>");
    expect(within(box).getAllByRole("link").map((a) => a.getAttribute("href"))).toEqual(["https://example.org/a"]);
    expect(within(box).getAllByRole("listitem")).toHaveLength(2);
  });
});
