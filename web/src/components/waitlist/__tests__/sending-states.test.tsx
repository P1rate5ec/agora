// The form tells the visitor what is really happening to the confirmation messages; the honeypot stays out of the way.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { setMockWaitlist } from "@/lib/api/mock/waitlist";
import { waitlist } from "@/lib/api/waitlist";
import { setLang } from "@/lib/i18n";
import { chooseOption } from "@/test/select";
import { WaitlistForm } from "../WaitlistForm";
import { WORDS } from "../wording";

beforeEach(() => { setMockMode(true); resetMock(); });
afterEach(() => { setLang("en"); setMockMode(null); vi.restoreAllMocks(); });

async function join(user: ReturnType<typeof userEvent.setup>) {
  await user.type(await screen.findByLabelText("E-mail address"), "ada@example.org");
  await chooseOption(screen.getByLabelText("Field of research"), "mathematics", user);
  await user.click(screen.getByRole("checkbox"));
  await user.click(screen.getByRole("button", { name: "Join the waitlist" }));
}

describe("waitlist sending states", () => {
  it.each([["slowed", WORDS.en.slowedNote, WORDS.en.slowedDone], ["paused", WORDS.en.pausedNote, WORDS.en.pausedDone]] as const)(
    "%s: said before and after signing up, never 'on its way'", async (sending, note, done) => {
      setMockWaitlist({ sending });
      const user = userEvent.setup();
      render(<WaitlistForm />);
      expect(await screen.findByText(note)).toBeInTheDocument();
      await join(user);
      expect(await screen.findByRole("heading", { name: WORDS.en.queuedTitle })).toHaveFocus();
      expect(screen.getByRole("status")).toHaveTextContent(done);
      expect(document.body.textContent).not.toContain("on its way");
    });

  it("the state at the moment of joining wins over the one the page loaded with", async () => {
    const user = userEvent.setup();
    render(<WaitlistForm />);
    await screen.findByLabelText("E-mail address");
    setMockWaitlist({ sending: "paused" });
    await join(user);
    expect(await screen.findByText(WORDS.en.pausedDone)).toBeInTheDocument();
  });

  it("full: no form, a way to look again, and the form comes back", async () => {
    setMockWaitlist({ sending: "full" });
    const user = userEvent.setup();
    render(<WaitlistForm />);
    expect(await screen.findByRole("heading", { name: WORDS.en.fullTitle })).toBeInTheDocument();
    expect(screen.queryByLabelText("E-mail address")).toBeNull();
    setMockWaitlist({ sending: "normal" });
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByLabelText("E-mail address")).toBeInTheDocument();
  });

  it("filled up while the visitor was typing: says so instead of claiming success", async () => {
    const user = userEvent.setup();
    render(<WaitlistForm />);
    await screen.findByLabelText("E-mail address");
    setMockWaitlist({ sending: "full" });
    await join(user);
    expect(await screen.findByRole("heading", { name: WORDS.en.fullTitle })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: WORDS.en.doneTitle })).toBeNull();
  });

  it("French has its own words for each state", async () => {
    setMockWaitlist({ sending: "paused" });
    act(() => setLang("fr"));
    render(<WaitlistForm />);
    expect(await screen.findByText(WORDS.fr.pausedNote)).toBeInTheDocument();
  });

  it("the hidden field is outside the tab order and the accessibility tree, and is sent only when filled", async () => {
    const spy = vi.spyOn(waitlist, "join");
    const user = userEvent.setup();
    render(<WaitlistForm />);
    await screen.findByLabelText("E-mail address");
    const trap = document.getElementById("wl-homepage") as HTMLInputElement;
    expect(trap.tabIndex).toBe(-1);
    expect(trap.autocomplete).toBe("off");
    expect(trap.closest("[aria-hidden=true]")).not.toBeNull();
    expect(screen.queryByRole("textbox", { name: WORDS.en.leaveEmpty })).toBeNull();
    await join(user);
    expect(spy.mock.calls[0]![0]).not.toHaveProperty("homepage");
  });
});
