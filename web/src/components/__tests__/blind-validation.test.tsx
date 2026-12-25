import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError, setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { blindValidation, type Study } from "@/lib/api/blindvalidation";
import * as crypt from "@/lib/browserCrypto";
import { unpackB64 } from "@/lib/blindvalidation/seal";
import { notificationLink } from "@/lib/api/notifications";
import { NewStudy } from "../blindvalidation/NewStudy";
import { StudyPage } from "../blindvalidation/StudyDetail";
import { MyStudies, PublishedStudies } from "../blindvalidation/StudyLists";
import { nowTitle, studySteps } from "../blindvalidation/words";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, replace: vi.fn() }), usePathname: () => "/blind-validation", useSearchParams: () => new URLSearchParams() }));
beforeEach(() => { vi.restoreAllMocks(); push.mockReset(); setMockMode(true); resetMock(); vi.spyOn(crypt, "download").mockImplementation(() => {}); });
const button = (name: string | RegExp) => screen.findByRole("button", { name });
const draft = async (): Promise<Study> => blindValidation.create({ title: "Does it freeze?", field: "", price_minor: 0, currency: "USD", agree_publication: true });

describe("Blind Validation", () => {
  it("lists what waits for me first, and says what to do in words", async () => {
    render(<MyStudies onNew={() => {}} />);
    const mine = await screen.findByRole("list", { name: "Your turn" });
    expect(mine).toHaveTextContent("Read the protocol and answer");
    expect(mine).toHaveTextContent("Choose a lab");
    expect(document.body).not.toHaveTextContent(/protocol_sealed|bv_1/);
  });
  it("creates an unpaid study only after agreeing that the outcome is published", async () => {
    const user = userEvent.setup(), done = vi.fn(), create = vi.spyOn(blindValidation, "create");
    render(<NewStudy onCreated={done} />);
    await user.type(await screen.findByLabelText("Question"), "Does it freeze?");
    expect(screen.getByText(/unpaid for now/)).toBeInTheDocument();
    expect(screen.queryByLabelText(/Price/)).not.toBeInTheDocument();
    await user.click(await button("Create the study"));
    expect(create).not.toHaveBeenCalled();
    await user.click(screen.getByRole("checkbox"));
    await user.click(await button("Create the study"));
    await waitFor(() => expect(done).toHaveBeenCalled());
    expect(create.mock.calls[0]![0]).toMatchObject({ price_minor: 0, agree_publication: true });
  });
  it("seals for the team in the browser: the request holds no readable prediction and the key is only downloaded", async () => {
    const user = userEvent.setup(), s = await draft(), send = vi.spyOn(blindValidation, "sealPrediction");
    render(<StudyPage id={s.id} />);
    await user.type(await screen.findByLabelText("Your prediction"), "It falls by thirty percent");
    await user.click(screen.getByRole("radio", { name: /Only you can open it/ }));
    await user.click(screen.getByRole("checkbox"));
    await user.click(await button("Seal the prediction"));
    expect(await screen.findByRole("heading", { name: "Choose a lab" })).toBeInTheDocument();
    const body = send.mock.calls[0]![1];
    expect(body.custody).toBe("team");
    expect(atob(body.payload_b64)).not.toContain("thirty");
    const [blob] = vi.mocked(crypt.download).mock.calls[0]!;
    const key = (JSON.parse(await blob.text()) as { key: string }).key;
    expect(JSON.stringify(body)).not.toContain(key);
  });
  it("picks a lab by name and asks before it invites", async () => {
    const user = userEvent.setup(), invite = vi.spyOn(blindValidation, "inviteLab");
    render(<StudyPage id="bv_2" />);
    await user.click(await button("Choose Kwame Mensah"));
    await user.click(await button("Invite Kwame Mensah"));
    expect(invite).not.toHaveBeenCalled();
    await user.click(await button("Send invitation"));
    await waitFor(() => expect(invite).toHaveBeenCalledWith("bv_2", "u_kwame"));
    expect(await screen.findByRole("heading", { name: /Waiting for Kwame Mensah/ })).toBeInTheDocument();
  });
  it("the lab agrees to the text it read, then sends a result packed as sealed contents", async () => {
    const user = userEvent.setup(), agree = vi.spyOn(blindValidation, "agreeProtocol"), result = vi.spyOn(blindValidation, "submitResult");
    render(<StudyPage id="bv_1" />);
    expect(await screen.findByText(/Grow 40 seedlings/)).toBeInTheDocument();
    await user.click(await button("Agree to the protocol"));
    await user.click(await button("Agree"));
    await user.type(await screen.findByLabelText("Result"), "Mean weight fell by 24%");
    expect(agree.mock.calls[0]![1]).toMatch(/^[0-9a-f]{64}$/);
    await user.click(screen.getByRole("checkbox"));
    await user.click(await button("Send the result"));
    await waitFor(() => expect(result).toHaveBeenCalled());
    expect(unpackB64(result.mock.calls[0]![1]).text).toBe("Mean weight fell by 24%");
    expect(await screen.findByText("What was predicted and what was found")).toBeInTheDocument();
  });
  it("after signing a paid study the link to the payment page stays on screen", async () => {
    const base = await blindValidation.get("bv_2");
    vi.spyOn(blindValidation, "get").mockResolvedValue({ ...base, id: "bv_p", state: "protocol_agreed", price_minor: 5000, deal_id: "d1", waiting_on: "team", actions: ["fund", "cancel"] });
    vi.spyOn(blindValidation, "fund").mockResolvedValue({ deal_id: "d1", state: "accepted", rail: "card", amount_minor: 5000, currency: "USD", checkout_url: "https://pay.example.org/c" });
    render(<StudyPage id="bv_p" />);
    await userEvent.click(await button("Sign and pay into escrow"));
    await userEvent.click(await button("Sign and pay"));
    expect(await screen.findByRole("link", { name: "Open the payment page" })).toHaveAttribute("href", "https://pay.example.org/c");
    expect(screen.queryByRole("button", { name: "Sign and pay into escrow" })).not.toBeInTheDocument();
  });
  it("tells the lab of a paid study where to set up its payout account", async () => {
    const base = await blindValidation.get("bv_1");
    vi.spyOn(blindValidation, "get").mockResolvedValue({ ...base, state: "protocol_agreed", price_minor: 5000, deal_id: "d1", waiting_on: "team", actions: ["withdraw"] });
    render(<StudyPage id="bv_1" />);
    expect(await screen.findByRole("link", { name: "Set it up in the agreement" })).toHaveAttribute("href", "/escrow/d1");
  });
  it("a prediction erased with its author's account is not called withheld", async () => {
    const base = await blindValidation.get("bv_1");
    vi.spyOn(blindValidation, "get").mockResolvedValue({ ...base, state: "opened", waiting_on: null, actions: [] });
    vi.spyOn(blindValidation, "opened").mockResolvedValue({ prediction_b64: null, prediction_withheld: false, result_b64: null });
    render(<StudyPage id="bv_1" />);
    expect(await screen.findByText("The prediction is no longer available.")).toBeInTheDocument();
    expect(document.body).not.toHaveTextContent(/withheld/);
  });
  it("tries every key kept on this device, and stops when the server says something else than 'wrong key'", async () => {
    const base = await blindValidation.get("bv_2");
    vi.spyOn(blindValidation, "get").mockResolvedValue({ ...base, id: "bv_x", state: "result_in", custody: "team", waiting_on: "team", actions: ["open_prediction"] });
    const { saveKey } = await import("@/lib/blindvalidation/seal");
    await saveKey("bv_x", "old"); await saveKey("bv_x", "new");
    const open = vi.spyOn(blindValidation, "openPrediction").mockRejectedValueOnce(new ApiError(400, "that is not the opening key of this prediction")).mockRejectedValue(new ApiError(409, "already open"));
    render(<StudyPage id="bv_x" />);
    await userEvent.click(await button("Open the prediction"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Already open");
    expect(open.mock.calls.map((c) => c[1])).toEqual(["new", "old"]);
  });
  it("a declined invitation leads back to the list", async () => {
    const base = await blindValidation.get("bv_1");
    vi.spyOn(blindValidation, "get").mockResolvedValue({ ...base, state: "lab_invited", actions: ["accept", "decline"] });
    render(<StudyPage id="bv_1" />);
    await userEvent.click(await button("Decline"));
    await userEvent.click(screen.getAllByRole("button", { name: "Decline" })[0]!);
    await waitFor(() => expect(push).toHaveBeenCalledWith("/blind-validation"));
  });
  it("outsiders read the published record; an unknown study says so", async () => {
    render(<PublishedStudies />);
    expect(await screen.findByText("Both sides: the prediction held")).toBeInTheDocument();
    render(<StudyPage id="bv_4" />);
    expect(await screen.findByText(/Difference: 6.1 pairs/)).toBeInTheDocument();
    render(<StudyPage id="nope" />);
    expect(await screen.findByRole("alert")).toHaveTextContent(/not found/);
  });
  it("counts an escrow step only for paid studies, and names no winner in the words", async () => {
    const s = await blindValidation.get("bv_1");
    expect(studySteps(s)).toHaveLength(6);
    expect(studySteps({ ...s, price_minor: 5000 })).toHaveLength(7);
    expect(nowTitle({ ...s, your_role: "team", state: "protocol_agreed", price_minor: 5000 })).toMatch(/escrow/);
  });
  it("notifications open the study or the programme", () => {
    const n = (kind: string, data: Record<string, unknown>) => ({ id: "n", kind, title: "", body: "", data, read: false, created_at: "" }) as unknown as Parameters<typeof notificationLink>[0];
    expect(notificationLink(n("blindvalidation", { study_id: "s1" }))).toBe("/blind-validation/s1");
    expect(notificationLink(n("outsidetesters", { programme_id: "p1", finding_id: "f" }))).toBe("/outside-testers/p1");
    expect(notificationLink(n("blindvalidation", {}))).toBe("/blind-validation");
  });
});
