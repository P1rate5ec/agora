import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { mockDb, resetMock } from "@/lib/api/mock/router";
import { profile } from "@/lib/api/profile";
import { requests } from "@/lib/api";
import { clearToasts, Toaster } from "@/components/kit";
import { ProfileActions } from "../ProfileActions";
import { ChipsInput } from "../ChipsInput";
import { ProfileEditor } from "../../ProfileEditor";
import { VisibilitySelect } from "../../VisibilitySelect";
import { SettingsNav } from "../../settings/SettingsNav";
import { Switch } from "../../settings/SettingsForms";
import { chooseOption } from "@/test/select";

const replace = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace }), usePathname: () => "/profile", useSearchParams: () => new URLSearchParams(), useParams: () => ({}) }));
vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a>,
}));

beforeEach(() => { setMockMode(true); resetMock(); });
afterEach(() => { vi.restoreAllMocks(); clearToasts(); });

describe("ProfileActions (someone else's profile)", () => {
  it("connects optimistically and keeps block/mute/report one tap away in the More sheet", async () => {
    const user = userEvent.setup();
    render(<><Toaster /><ProfileActions userId="u_sofia" name="Sofía" /></>);
    await user.click(await screen.findByRole("button", { name: "Connect" }));
    expect(screen.getByRole("button", { name: "Request sent" })).toBeDisabled();
    expect(await screen.findByText("Request sent to Sofía.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "More for Sofía" }));
    const sheet = screen.getByRole("dialog", { name: "Sofía" });
    for (const name of ["Block", "Mute", "Restrict", "Report"]) expect(within(sheet).getByRole("button", { name })).toBeInTheDocument();
    await user.click(within(sheet).getByRole("button", { name: "Block" }));
    await user.click(within(sheet).getByRole("button", { name: "Block Sofía" }));
    expect(await within(sheet).findByText("Sofía is blocked.")).toBeInTheDocument();
    expect(mockDb().blocks).toContain("u_sofia");
  });

  it("rolls the request back and says why when the server refuses", async () => {
    vi.spyOn(requests, "send").mockRejectedValue(new Error("This member is not taking requests."));
    const user = userEvent.setup();
    render(<><Toaster /><ProfileActions userId="u_sofia" name="Sofía" /></>);
    await user.click(await screen.findByRole("button", { name: "Connect" }));
    expect(await screen.findByText("This member is not taking requests.")).toHaveAttribute("role", "alert");
    expect(screen.getByRole("button", { name: "Connect" })).toBeEnabled();
  });

  it("shows Connected and a Message link for a connection", async () => {
    render(<ProfileActions userId="u_lin" name="Lin" />);
    expect(await screen.findByRole("link", { name: "Message" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Connect" })).toBeNull();
  });
});

describe("ProfileEditor", () => {
  it("enables Save only after a change, saves visibility too and confirms with a toast", async () => {
    const me = await profile.me();
    const onSaved = vi.fn();
    const user = userEvent.setup();
    render(<><Toaster /><ProfileEditor initial={me} onSaved={onSaved} onCancel={() => undefined} /></>);
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    await user.type(screen.getByLabelText("Bio"), " Hello.");
    await chooseOption(screen.getByLabelText("Who can see Bio"), "private", user);
    expect(screen.getByText("Unsaved changes")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(mockDb().profiles.u_ada!.bio).toMatch(/Hello\.$/);
    expect(mockDb().profiles.u_ada!.visibility.bio).toBe("private");
    expect(await screen.findByText("Profile saved")).toBeInTheDocument();
  });

  it("asks before throwing away unsaved changes", async () => {
    const me = await profile.me();
    const onCancel = vi.fn();
    const user = userEvent.setup();
    render(<ProfileEditor initial={me} onSaved={() => undefined} onCancel={onCancel} />);
    await user.type(screen.getByLabelText("Display name"), "x");
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onCancel).not.toHaveBeenCalled();
    await user.click(within(screen.getByRole("dialog", { name: "Discard your changes?" })).getByRole("button", { name: "Discard" }));
    expect(onCancel).toHaveBeenCalled();
  });
});

describe("ChipsInput and VisibilitySelect", () => {
  it("adds on comma or Enter, ignores duplicates and removes the last chip with Backspace", async () => {
    let v: string[] = [];
    const user = userEvent.setup();
    const { rerender } = render(<ChipsInput id="x" label="Topics" value={v} onChange={(n) => (v = n)} />);
    await user.type(screen.getByLabelText("Topics"), "Waves,");
    rerender(<ChipsInput id="x" label="Topics" value={v} onChange={(n) => (v = n)} />);
    await user.type(screen.getByLabelText("Topics"), "waves{enter}");
    expect(v).toEqual(["Waves"]);
    rerender(<ChipsInput id="x" label="Topics" value={v} onChange={(n) => (v = n)} />);
    await user.type(screen.getByLabelText("Topics"), "{backspace}");
    expect(v).toEqual([]);
  });

  it("explains every level in plain words", async () => {
    const user = userEvent.setup();
    render(<VisibilitySelect id="v" label="Bio" value="matches" onChange={() => undefined} />);
    await user.click(screen.getByRole("button", { name: "What the levels mean (Bio)" }));
    const sheet = screen.getByRole("dialog", { name: "Who can see this" });
    for (const l of ["Public", "Followers", "Matches only", "Just me"]) expect(within(sheet).getByText(l)).toBeInTheDocument();
  });
});

describe("Settings section navigation (C4)", () => {
  it("jumps to a section and marks it current", async () => {
    const scroll = vi.fn();
    Element.prototype.scrollIntoView = scroll;
    const user = userEvent.setup();
    render(<>
      <SettingsNav groups={[{ id: "g-a", label: "Account", glyph: "person" }, { id: "g-b", label: "Safety", glyph: "protect" }]} />
      <section id="g-a" tabIndex={-1}>A</section><section id="g-b" tabIndex={-1}>B</section>
    </>);
    const nav = screen.getByRole("navigation", { name: "Settings sections" });
    await user.click(within(nav).getByRole("link", { name: "Safety" }));
    expect(scroll).toHaveBeenCalled();
    expect(within(nav).getByRole("link", { name: "Safety" })).toHaveAttribute("aria-current", "location");
    expect(document.getElementById("g-b")).toHaveFocus();
    expect(window.location.hash).toBe("#g-b");
  });

  it("switches are labelled checkboxes with the switch role", async () => {
    const on = vi.fn();
    const user = userEvent.setup();
    render(<Switch id="s" checked={false} onChange={on} hint="Helper">Include message text</Switch>);
    await user.click(screen.getByRole("switch", { name: "Include message text" }));
    expect(on).toHaveBeenCalledWith(true);
  });
});

describe("Onboarding finish screen", () => {
  it("welcomes the member and leads to Discover", async () => {
    vi.spyOn(profile, "finish").mockResolvedValue(undefined as never);
    vi.spyOn(profile, "saveChapter").mockResolvedValue(undefined as never);
    mockDb().onboarding.chapters = { you: { saved_at: "x", skipped: false }, intent: { saved_at: "x", skipped: false } };
    const { default: OnboardingPage } = await import("@/app/onboarding/page");
    const user = userEvent.setup();
    render(<OnboardingPage />);
    await user.click(await screen.findByRole("button", { name: "Finish" }));
    expect(await screen.findByRole("heading", { name: "Welcome to Agora" })).toBeInTheDocument();
    expect(replace).not.toHaveBeenCalled();
    await act(async () => { await user.click(screen.getByRole("button", { name: /Find people on Discover/ })); });
    expect(replace).toHaveBeenCalledWith("/discover");
  });
});
