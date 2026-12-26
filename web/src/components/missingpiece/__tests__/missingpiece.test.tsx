import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import MissingPiecePage from "@/app/(app)/missing-piece/page";
import { Toaster } from "@/components/kit";
import { missingpiece } from "@/lib/api/missingpiece";
import { ApiError, setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { axeViolations } from "@/test/axe";
import { chooseOption } from "@/test/select";
import { PostRequest } from "../PostRequest";
import { RequestDetail } from "../RequestDetail";

let query = "";
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/missing-piece", useSearchParams: () => new URLSearchParams(query) }));
beforeEach(() => { vi.restoreAllMocks(); setMockMode(true); resetMock(); query = ""; });

describe("Missing Piece screen", () => {
  it("shows why I was asked and lets me help with a note; the author's name links to a profile", async () => {
    const user = userEvent.setup();
    const respond = vi.spyOn(missingpiece, "respond");
    const { container } = render(<MissingPiecePage />);
    const card = (await screen.findByText(/crossed random effects/)).closest("article")!;
    expect(within(card).getByText(/Why you: Your profile mentions: Bayesian inference/)).toBeInTheDocument();
    expect(within(card).getByRole("link", { name: "Sofía Ramírez" })).toHaveAttribute("href", "/profile/u_sofia");
    expect(await axeViolations(container)).toEqual([]);
    await user.click(within(card).getByRole("button", { name: "I can help" }));
    const sheet = await screen.findByRole("dialog", { name: "Offer to help" });
    expect(await axeViolations(sheet)).toEqual([]);
    await user.type(within(sheet).getByLabelText(/Note/), "Drop the plate effect first.");
    await user.click(within(sheet).getByRole("button", { name: "Offer to help" }));
    expect(respond).toHaveBeenCalledWith("mp_1", "help", "Drop the plate effect first.");
    expect(await screen.findByText("You offered to help")).toBeInTheDocument();
  });

  it("declines, and suggests a connection", async () => {
    const user = userEvent.setup();
    const refer = vi.spyOn(missingpiece, "refer");
    render(<MissingPiecePage />);
    await user.click(await screen.findByRole("button", { name: "Not for me" }));
    expect(await screen.findByText("You said no")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Suggest someone" }));
    const sheet = await screen.findByRole("dialog", { name: "Suggest someone" });
    await waitFor(() => expect(within(sheet).getByRole("combobox")).toHaveTextContent("Choose a person"));
    const people = await import("@/lib/api").then((m) => m.requests.connections());
    const pick = people.find((p) => p.user_id !== "u_sofia")!;
    await chooseOption(within(sheet).getByRole("combobox"), pick.user_id, user);
    await user.click(within(sheet).getByRole("button", { name: "Ask them" }));
    expect(refer).toHaveBeenCalledWith("mp_1", pick.user_id);
  });

  it("tabs: my requests, the board, and turning questions off", async () => {
    const user = userEvent.setup();
    render(<MissingPiecePage />);
    await user.click(screen.getByRole("tab", { name: "Yours" }));
    expect(await screen.findByRole("link", { name: "2 people offered to help" })).toHaveAttribute("href", "/missing-piece/mp_mine");
    await user.click(screen.getByRole("tab", { name: "Open board" }));
    expect(await screen.findByText(/hourly buoy data/)).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Settings" }));
    const sw = await screen.findByRole("switch", { name: /Ask me when my skills could help/ });
    expect(sw).toBeChecked();
    await user.click(sw);
    await waitFor(() => expect(sw).not.toBeChecked());
    expect((await missingpiece.settings()).pings_enabled).toBe(false);
  });

  it("follows ?tab=, and shows errors with a retry and a helpful empty state", async () => {
    query = "tab=mine";
    const list = vi.spyOn(missingpiece, "mine").mockRejectedValueOnce(new ApiError(503, "Agora is not reachable right now.")).mockResolvedValue([]);
    const user = userEvent.setup();
    render(<MissingPiecePage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Agora is not reachable right now.");
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("You have not asked for anything yet")).toBeInTheDocument();
    expect(list).toHaveBeenCalledTimes(2);
  });
});

describe("Posting", () => {
  it("asks for a title and something to match on, keeps payment off, and sends the choice of audience", async () => {
    const user = userEvent.setup();
    const create = vi.spyOn(missingpiece, "create");
    const done = vi.fn();
    const { container } = render(<PostRequest onDone={done} onCancel={() => {}} />);
    await user.click(screen.getByRole("button", { name: "Post and find people" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Say in one line what is missing.");
    await user.type(screen.getByLabelText("What is missing?"), "Need a stable solver");
    await user.click(screen.getByRole("button", { name: "Post and find people" }));
    expect(screen.getByRole("alert")).toHaveTextContent(/at least one skill/);
    await user.type(screen.getByLabelText("Skills that would help"), "Julia{Enter}");
    expect(screen.queryByRole("checkbox", { name: /Payment/ })).toBeNull();
    expect(screen.getByRole("radio", { name: /Only the people we ask/ })).toBeChecked();
    await user.click(screen.getByRole("radio", { name: /open board/ }));
    await user.click(screen.getByRole("checkbox", { name: /Help in return/ }));
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Post and find people" }));
    await waitFor(() => expect(done).toHaveBeenCalled());
    expect(create).toHaveBeenCalledWith({ title: "Need a stable solver", description: "", skills: ["Julia"], field: "", offers: ["skill_swap"], visibility: "board", group_id: null });
  });

  it("shows the server's reason when it refuses", async () => {
    const user = userEvent.setup();
    vi.spyOn(missingpiece, "create").mockRejectedValue(new ApiError(409, "you can have 10 open requests; close one first"));
    render(<PostRequest initialTitle="Stuck" onDone={() => {}} onCancel={() => {}} />);
    await user.type(screen.getByLabelText("Details"), "More");
    await user.click(screen.getByRole("button", { name: "Post and find people" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("You can have 10 open requests; close one first.");
  });
});

describe("Request detail", () => {
  it("one tap from an offer to a connect request, or to a group I run", async () => {
    const user = userEvent.setup();
    const connect = vi.spyOn(missingpiece, "connect");
    const invite = vi.spyOn(missingpiece, "invite");
    const { container } = render(<><RequestDetail id="mp_mine" /><Toaster /></>);
    const lin = (await screen.findByRole("link", { name: "Lin Haoran" })).closest("li")!;
    expect(await axeViolations(container)).toEqual([]);
    await user.click(within(lin).getByRole("button", { name: "Connect" }));
    const sheet = await screen.findByRole("dialog", { name: "Connect with Lin Haoran" });
    await waitFor(() => expect(within(sheet).getByLabelText("Note")).toHaveValue("Thank you for offering to help with “Our bloom model diverges when the time step changes”. Can we talk?"));
    await user.click(within(sheet).getByRole("button", { name: "Send request" }));
    expect(connect).toHaveBeenCalledWith("mp_mine", "u_lin", expect.stringContaining("Can we talk?"));
    expect(await screen.findByText(/Connect request sent/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "See it" })).toHaveAttribute("href", "/requests");
    const kwame = screen.getByRole("link", { name: "Kwame Mensah" }).closest("li")!;
    await user.click(within(kwame).getByRole("button", { name: "Invite to a group" }));
    const g = await screen.findByRole("dialog", { name: "Invite Kwame Mensah to a group" });
    await waitFor(() => expect(within(g).getByRole("button", { name: "Send invitation" })).toBeEnabled());
    await user.click(within(g).getByRole("button", { name: "Send invitation" }));
    expect(invite).toHaveBeenCalledWith("mp_mine", "u_kwame", "g_bayes");
  });

  it("closing asks whether it worked and who helped", async () => {
    const user = userEvent.setup();
    const close = vi.spyOn(missingpiece, "close");
    render(<RequestDetail id="mp_mine" />);
    await screen.findByRole("link", { name: "Lin Haoran" });
    await user.click(screen.getByRole("button", { name: "Close this request" }));
    const sheet = await screen.findByRole("dialog", { name: "Close this request" });
    await user.click(within(sheet).getByRole("radio", { name: "Partly" }));
    await chooseOption(within(sheet).getByLabelText("Who helped?"), "u_lin", user);
    await user.click(within(sheet).getByRole("button", { name: "Close request" }));
    expect(close).toHaveBeenCalledWith("mp_mine", { helper_id: "u_lin", outcome: "partly", note: "" });
    expect(await screen.findByText("It helped, partly")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Close this request" })).not.toBeInTheDocument();
  });

  it("someone who was not asked gets a plain answer", async () => {
    render(<RequestDetail id="nope" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("This request is closed, or it was never shared with you.");
  });
});
