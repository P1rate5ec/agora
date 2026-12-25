import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError, setMockMode } from "@/lib/api/http";
import { mockDb, resetMock } from "@/lib/api/mock/router";
import { requests } from "@/lib/api";
import { clearToasts, Toaster } from "@/components/kit";
import { ConnectSheet } from "@/components/ConnectSheet";
import { ProfileActions } from "@/components/profile/ProfileActions";
import { InterviewBox } from "@/app/(app)/requests/InterviewBox";
import { askAgainMessage } from "@/lib/askAgain";

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a>,
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/profile", useSearchParams: () => new URLSearchParams(), useParams: () => ({}) }));

beforeEach(() => { setMockMode(true); resetMock(); });
afterEach(() => { clearToasts(); vi.restoreAllMocks(); });

const refusal = new ApiError(429, "You can ask again on 24 January 2027.");

describe("Connect form", () => {
  it("offers three prompts that start a line of the note", async () => {
    const onSend = vi.fn();
    const user = userEvent.setup();
    render(<ConnectSheet open name="Sofía" userId="u1" onClose={() => undefined} onSend={onSend} />);
    for (const name of ["What caught your eye", "What you hope for", "Time you have in mind"]) {
      await user.click(screen.getByRole("button", { name }));
      await user.type(screen.getByLabelText("Short note"), "x");
    }
    await user.click(screen.getByRole("button", { name: "Send request" }));
    expect(onSend).toHaveBeenCalledWith("What caught my eye: x\nWhat I hope for: x\nTime I have in mind: x");
  });

  it("sends a suggested time when one is picked", async () => {
    const onSend = vi.fn();
    const user = userEvent.setup();
    render(<ConnectSheet open name="Sofía" userId="u1" onClose={() => undefined} onSend={onSend} />);
    await user.type(screen.getByLabelText("Suggest a time to talk (optional)"), "2099-01-12T15:00");
    await user.click(screen.getByRole("button", { name: "Send request" }));
    expect(onSend).toHaveBeenCalledWith("", new Date("2099-01-12T15:00").toISOString());
  });

  it("opens from a profile, so the note can be written there too", async () => {
    const send = vi.spyOn(requests, "send");
    const user = userEvent.setup();
    render(<><Toaster /><ProfileActions userId="u_sofia" name="Sofía" /></>);
    await user.click(await screen.findByRole("button", { name: "Connect" }));
    expect(send).not.toHaveBeenCalled();
    await user.type(screen.getByLabelText("Short note"), "Hello");
    await user.click(screen.getByRole("button", { name: "Send request" }));
    expect(send).toHaveBeenCalledWith("u_sofia", "Hello", undefined);
    expect(mockDb().requests.some((r) => r.to_user_id === "u_sofia" && r.note === "Hello")).toBe(true);
  });
});

describe("Waiting period", () => {
  it("is worded kindly", () => {
    expect(askAgainMessage(refusal, "Sofía")).toBe("You asked Sofía not long ago. You can ask again on 24 January 2027.");
    expect(askAgainMessage(new ApiError(429, "daily connect request limit reached"), "Sofía")).toBeNull();
    expect(askAgainMessage(new Error("x"), "Sofía")).toBeNull();
  });

  it("shows on a profile as a note, not as an error", async () => {
    vi.spyOn(requests, "send").mockRejectedValue(refusal);
    const user = userEvent.setup();
    render(<><Toaster /><ProfileActions userId="u_sofia" name="Sofía" /></>);
    await user.click(await screen.findByRole("button", { name: "Connect" }));
    await user.click(screen.getByRole("button", { name: "Send request" }));
    const note = await screen.findByText("You asked Sofía not long ago. You can ask again on 24 January 2027.");
    expect(note).toHaveAttribute("role", "status");
    expect(document.querySelector(".pv-err[role=alert]")).toBeNull();
  });
});

describe("Without a video service", () => {
  it("offers the chat and no call link", () => {
    render(<InterviewBox iv={{ id: "i", kind: "pair", conversation_id: "dm:1,2", jitsi_url: null, status: "open" }} />);
    expect(screen.getByRole("link", { name: "Open the intro chat" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Join the video call" })).toBeNull();
    expect(screen.queryByText("Intro call")).toBeNull();
    expect(screen.getByText("After you talk: good fit?")).toBeInTheDocument();
  });
});
