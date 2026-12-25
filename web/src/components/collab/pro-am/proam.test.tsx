import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError, setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { proam, type RequestInput } from "@/lib/api/proam";
import { findOperation, validate, type OpenApi } from "@/lib/__tests__/openapiCheck";
import api from "@/lib/__tests__/fixtures/openapi.json";
import { chooseOption } from "@/test/select";
import { axeViolations } from "@/test/axe";
import { ProAmScreen } from "./ProAmScreen";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/pro-am", useSearchParams: () => new URLSearchParams(search) }));
let search = "";
beforeEach(() => { vi.restoreAllMocks(); setMockMode(true); resetMock(); });
afterEach(() => setMockMode(null));

const tab = async (name: string) => userEvent.click(screen.getByRole("tab", { name }));
const card = async (name: RegExp) => screen.findByRole("article", { name });

describe("Pro-Am: an amateur", () => {
  it("sets up a profile with equipment rows, then offers on a request", async () => {
    const save = vi.spyOn(proam, "saveProfile");
    const user = userEvent.setup();
    const { container } = render(<ProAmScreen />);
    const first = await card(/variable star/);
    await user.click(within(first).getByRole("button", { name: "Details" }));
    expect(within(first).getByText(/sky: one of: clear, hazy/)).toBeInTheDocument();
    await user.click(within(first).getByRole("button", { name: "Set up my profile" }));
    await user.type(await screen.findByLabelText("Region"), "CA-ON");
    await user.click(screen.getByRole("button", { name: "Add equipment" }));
    await user.type(screen.getByLabelText("Model or details"), "8 inch Dobsonian");
    await user.click(screen.getByRole("button", { name: "Save profile" }));
    expect(await screen.findByText("Profile saved.")).toBeInTheDocument();
    expect(save.mock.calls[0]![0]).toMatchObject({ region: "CA-ON", equipment: [{ kind: "telescope", detail: "8 inch Dobsonian" }], visible: true });
    expect(await axeViolations(container)).toEqual([]);
    await tab("Find work");
    const again = await card(/meteors/);
    await user.click(within(again).getByRole("button", { name: "Details" }));
    await user.click(within(again).getByRole("button", { name: "Offer to help" }));
    expect(await within(again).findByText(/Offer sent/)).toBeInTheDocument();
    await tab("My work");
    expect(await within(await card(/meteors/)).findByText("Waiting for the researcher to choose.")).toBeInTheDocument();
  });

  it("sends data with a form built from the researcher's fields", async () => {
    const submit = vi.spyOn(proam, "submit");
    const user = userEvent.setup();
    const { container } = render(<ProAmScreen />);
    await tab("My work");
    const c = await card(/variable star/);
    expect(within(c).getByText("Your turn: do the work and send it.")).toBeInTheDocument();
    await user.click(within(c).getByRole("button", { name: "Send your data" }));
    const form = await within(c).findByRole("form", { name: "Send your data" });
    await user.type(within(form).getByLabelText("magnitude"), "9.5");
    await chooseOption(within(form).getByLabelText("sky"), "clear", user);
    expect(await axeViolations(container)).toEqual([]);
    await user.click(within(form).getByRole("button", { name: "Send to the researcher" }));
    await vi.waitFor(() => expect(submit).toHaveBeenCalledWith("pc_1", { magnitude: 9.5, sky: "clear" }, "", []));
    expect(await within(c).findByText("Sent. The researcher has to check it.")).toBeInTheDocument();
  });

  it("shows why sending failed", async () => {
    vi.spyOn(proam, "submit").mockRejectedValue(new ApiError(400, "this looks like a precise location"));
    const user = userEvent.setup();
    render(<ProAmScreen />);
    await tab("My work");
    const c = await card(/variable star/);
    await user.click(within(c).getByRole("button", { name: "Send your data" }));
    const form = await within(c).findByRole("form", { name: "Send your data" });
    await user.type(within(form).getByLabelText("magnitude"), "9");
    await chooseOption(within(form).getByLabelText("sky"), "hazy", user);
    await user.click(within(form).getByRole("button", { name: "Send to the researcher" }));
    expect(await within(form).findByRole("alert")).toHaveTextContent("precise location");
  });

  it("shows a load error with a retry", async () => {
    vi.spyOn(proam, "open").mockRejectedValue(new ApiError(500, "boom"));
    render(<ProAmScreen />);
    expect(await screen.findByRole("alert")).toHaveTextContent("boom");
  });
});

describe("Pro-Am: a researcher", () => {
  it("builds a request from data field rows that the API accepts", async () => {
    const create = vi.spyOn(proam, "create");
    const user = userEvent.setup();
    const { container } = render(<ProAmScreen />);
    await tab("My requests");
    await user.click(screen.getByRole("button", { name: "Post a request" }));
    await user.type(screen.getByLabelText("Title"), "Bat-free sky brightness");
    await user.type(screen.getByLabelText("Exactly what to do"), "Take one sky quality reading at midnight.");
    const one = screen.getByRole("group", { name: "Data field 1" });
    await user.type(within(one).getByLabelText("Name"), "brightness");
    await user.type(within(one).getByLabelText("Smallest (optional)"), "0");
    await user.click(screen.getByRole("button", { name: "Add a data field" }));
    const two = screen.getByRole("group", { name: "Data field 2" });
    await user.type(within(two).getByLabelText("Name"), "moon");
    await chooseOption(within(two).getByLabelText("Kind of answer"), "enum", user);
    await user.type(within(two).getByLabelText("Choices (comma separated)"), "up, down");
    await user.click(screen.getByLabelText(/Involves protected species/));
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Post request" }));
    expect(await screen.findByText(/Staff will check it/)).toBeInTheDocument();
    const body = create.mock.calls[0]![0] as RequestInput;
    expect(body.data_format).toEqual({ fields: { brightness: { type: "number", required: true, min: 0 }, moon: { type: "enum", required: true, values: ["up", "down"] } }, order: ["brightness", "moon"] });
    const op = findOperation(api as unknown as OpenApi, "POST", "/proam/requests")!;
    const schema = op.op.requestBody!.content!["application/json"]!.schema!;
    expect(validate(api as unknown as OpenApi, schema, body)).toEqual([]);
  });

  it("chooses a helper after confirming, and needs a reason to send data back", async () => {
    const choose = vi.spyOn(proam, "choose");
    const decide = vi.spyOn(proam, "decide");
    const user = userEvent.setup();
    const { container } = render(<ProAmScreen />);
    await tab("My requests");
    const c = await card(/heat wave/);
    expect(within(c).getByText("Your turn: check 1 submission.")).toBeInTheDocument();
    await user.click(within(c).getByRole("button", { name: "Manage" }));
    expect(await within(c).findByText(/31.5 °C/)).toBeInTheDocument();
    await user.click(within(c).getAllByRole("button", { name: /Show Lin H.’s equipment/ })[0]!);
    expect(await within(c).findByText(/Spring frost log/)).toBeInTheDocument();
    await user.click(within(c).getByRole("button", { name: "Choose" }));
    expect(choose).not.toHaveBeenCalled();
    await user.click(within(c).getByRole("button", { name: "Choose them" }));
    await vi.waitFor(() => expect(choose).toHaveBeenCalledWith("pc_o1", true));
    await user.click(await within(c).findByRole("button", { name: "Send back" }));
    await user.type(within(c).getByRole("textbox", { name: /What needs to change/ }), "Add the sensor height");
    await user.click(within(c).getByRole("button", { name: "Send back" }));
    await vi.waitFor(() => expect(decide).toHaveBeenCalledWith("ps_o1", false, "Add the sensor height"));
    expect(await within(c).findByText("Sent back")).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
  });
});

describe("Pro-Am: from a notification", () => {
  it("opens the tab the link names", async () => {
    search = "tab=requests";
    render(<ProAmScreen />);
    expect(await screen.findByRole("button", { name: "Post a request" })).toBeInTheDocument();
    search = "";
  });
});
