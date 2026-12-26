import { beforeEach, describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { OnboardingReminder, remindsOn } from "../OnboardingReminder";

beforeEach(() => window.sessionStorage.clear());

describe("the profile reminder", () => {
  it("belongs to Home and the profile pages, and to no other screen", () => {
    for (const p of ["/home", "/profile", "/profile/edit", "/profile/u_lin"]) expect(remindsOn(p), p).toBe(true);
    for (const p of ["/home/post/s1", "/discover", "/requests", "/questions", "/chats", "/chats/open", "/notifications", "/settings", "/profiles"])
      expect(remindsOn(p), p).toBe(false);
  });

  it("comes back when the member returns to one of those pages, until dismissed", async () => {
    const { rerender } = render(<OnboardingReminder show pathname="/home" />);
    expect(screen.getByRole("link", { name: "Continue" })).toHaveAttribute("href", "/onboarding");
    rerender(<OnboardingReminder show pathname="/discover" />);
    expect(screen.queryByRole("complementary")).toBeNull();
    rerender(<OnboardingReminder show pathname="/profile" />);
    await userEvent.setup().click(screen.getByRole("button", { name: "Dismiss for now" }));
    rerender(<OnboardingReminder show pathname="/home" />);
    expect(screen.queryByRole("complementary")).toBeNull();
  });

  it("stays away once onboarding is finished", () => {
    render(<OnboardingReminder show={false} pathname="/home" />);
    expect(screen.queryByRole("complementary")).toBeNull();
  });
});
