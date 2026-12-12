import { describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ProfileView } from "../ProfileView";
import type { Profile } from "@/lib/api/profile";

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a>,
}));

const p = { user_id: "u1", display_name: "Ada", bio: "", fields: ["Ecology"], methods: [], topics: [], goals: [], career_stage: "postdoc",
  open_questions: [], languages: [], links: {}, visibility: {} } as unknown as Profile;

describe("ProfileView", () => {
  it("shows the career stage by its label, not the stored value, and fields as chips", () => {
    render(<ProfileView p={p} />);
    expect(screen.getByText("Postdoc")).toBeInTheDocument();
    expect(screen.queryByText("postdoc")).toBeNull();
    expect(within(screen.getByRole("list", { name: "Fields" })).getByText("Ecology")).toBeInTheDocument();
  });
  it("keeps a value it has no label for", () => {
    render(<ProfileView p={{ ...p, career_stage: "Research fellow", fields: [] }} />);
    expect(screen.getByText("Research fellow")).toBeInTheDocument();
  });
  it("leaves someone else's empty sections out entirely", () => {
    render(<ProfileView p={p} works={[]} posts={[]} />);
    expect(screen.queryByRole("heading", { name: /Methods/ })).toBeNull();
    expect(screen.queryByRole("heading", { name: /Open questions/ })).toBeNull();
    expect(screen.queryByText(/hidden/i)).toBeNull();
  });
  it("prompts you to fill your own empty sections and opens the editor there", async () => {
    const onEdit = vi.fn();
    const user = userEvent.setup();
    render(<ProfileView p={p} own onEdit={onEdit} works={[]} posts={[]} />);
    await user.click(screen.getByRole("button", { name: "Add methods" }));
    expect(onEdit).toHaveBeenCalledWith("research");
    await user.click(screen.getByRole("button", { name: /Add a short bio/ }));
    expect(onEdit).toHaveBeenCalledWith("basics");
    expect(screen.getByRole("link", { name: "Change your avatar" })).toHaveAttribute("href", "/profile/avatar");
  });
  it("shows placeholders while papers and posts load", () => {
    render(<ProfileView p={p} />);
    expect(screen.getAllByRole("status", { name: "Loading" }).length).toBeGreaterThan(0);
  });
});
