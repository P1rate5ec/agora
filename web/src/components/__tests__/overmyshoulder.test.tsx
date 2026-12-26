import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import Page from "@/app/(app)/over-my-shoulder/page";
import { OverMyShoulder } from "../oms/OverMyShoulder";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { setMockFeatures, resetFeatures } from "@/lib/api/mock/features";

beforeEach(() => { setMockMode(true); resetMock(); setMockFeatures({ assists: "ga" }); });
afterEach(() => { setMockMode(null); resetFeatures(); vi.restoreAllMocks(); });

const tab = () => {
  const t = { opener: {} as unknown, location: { replace: vi.fn() }, close: vi.fn() };
  vi.spyOn(window, "open").mockImplementation(() => t as unknown as Window);
  return t;
};
const card = async (name: string) => within((await screen.findByText(name)).closest("li")!);

describe("Over My Shoulder: the person asking", () => {
  it("sends a request and shows it, without any ids or state words", async () => {
    render(<OverMyShoulder />);
    await userEvent.type(screen.getByLabelText("Instrument or setup"), "HPLC");
    await userEvent.type(screen.getByLabelText("What is wrong?"), "Pressure spikes");
    await userEvent.click(screen.getByRole("button", { name: "Request help" }));
    const c = await card("HPLC");
    expect(c.getByText(/Looking for a helper/)).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/oms_|u_lin|u_ada|dispatching|ping_status/);
  });

  it("agrees to the camera rules before the call opens in a new tab", async () => {
    const t = tab();
    render(<OverMyShoulder />);
    const c = await card("Confocal microscope");
    expect(c.getByText(/Lin Haoran is ready to help you/)).toBeInTheDocument();
    await userEvent.click(c.getByRole("button", { name: "Join the video call" }));
    expect(window.open).not.toHaveBeenCalled();
    expect(c.getByText(/Do not show patient data/)).toBeInTheDocument();
    await userEvent.click(c.getByRole("button", { name: "Agree and join" }));
    await vi.waitFor(() => expect(t.location.replace).toHaveBeenCalledWith("https://meet.jit.si/agora-mock-session"));
    expect(t.opener).toBeNull();
  });

  it("marks done, rates once and can thank the helper", async () => {
    render(<OverMyShoulder />);
    const c = await card("Confocal microscope");
    await userEvent.click(c.getByRole("button", { name: "Mark as done" }));
    const form = await screen.findByRole("form", { name: "Rate the session" });
    await userEvent.click(within(form).getByRole("checkbox"));
    await userEvent.click(within(form).getByRole("button", { name: "Save rating" }));
    await vi.waitFor(() => expect(screen.queryByRole("form", { name: "Rate the session" })).toBeNull());
  });
});

describe("Over My Shoulder: the helper", () => {
  it("accepts a ping after the camera rules and gets the helper's actions", async () => {
    const t = tab();
    render(<OverMyShoulder />);
    const c = await card("Flow cytometer");
    expect(c.getByText("Urgent")).toBeInTheDocument();
    await userEvent.click(c.getByRole("button", { name: "Help now" }));
    await userEvent.click(c.getByRole("button", { name: "Agree and join" }));
    await vi.waitFor(() => expect(t.location.replace).toHaveBeenCalled());
    expect(await screen.findByText(/You are helping Sofia Reyes/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "I cannot help after all" })).toBeInTheDocument();
  });

  it("can report a ping or pass on it", async () => {
    render(<OverMyShoulder />);
    const c = await card("Flow cytometer");
    await userEvent.click(c.getByRole("button", { name: "Report" }));
    await userEvent.click(c.getByRole("button", { name: "Send report" }));
    expect(await c.findByText("Report sent to the moderators.")).toBeInTheDocument();
    await userEvent.click(c.getByRole("button", { name: "Not me" }));
    await vi.waitFor(() => expect(screen.queryByText("Flow cytometer")).toBeNull());
  });

  it("sets up a profile with hours, then goes on and off call", async () => {
    render(<OverMyShoulder />);
    await userEvent.click(await screen.findByRole("button", { name: "Become a helper" }));
    await userEvent.type(screen.getByLabelText("Instruments and techniques you can help with"), "confocal, qPCR");
    await userEvent.click(screen.getByRole("button", { name: "Add hours" }));
    expect(screen.getByRole("checkbox", { name: "Monday" })).toBeChecked();
    await userEvent.click(screen.getByRole("button", { name: "Save helper profile" }));
    await userEvent.click(await screen.findByRole("button", { name: "On call for 1 hour" }));
    expect(await screen.findByText(/You are on call until/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Go off call" }));
    expect(await screen.findByText(/You are not on call/)).toBeInTheDocument();
  });
});

describe("Over My Shoulder page", () => {
  it("shows nothing to use while the feature is off", async () => {
    render(<Page />);
    expect(await screen.findByRole("heading", { name: "Over My Shoulder" })).toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "Request help" })).toBeNull();
  });
  it("shows the tool once it is on", async () => {
    setMockFeatures({ overmyshoulder: "labs" });
    render(<Page />);
    expect(await screen.findByRole("form", { name: "Request help" })).toBeInTheDocument();
  });
});
