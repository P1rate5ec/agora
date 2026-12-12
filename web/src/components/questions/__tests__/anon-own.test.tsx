// Review C-low: your own anonymous post must not say "yours" on screen (a glance at the screen would give you away).
import { expect, it } from "vitest";
import { render } from "@testing-library/react";
import { AuthorLine } from "../parts";

it("renders no 'yours' mark on your own anonymous post", () => {
  const { container } = render(<AuthorLine author={{ display_name: "Anonymous member", anonymous: true, mine: true, user_id: null } as never} at="2026-12-01T00:00:00Z" />);
  expect(container.textContent).toContain("Anonymous member");
  expect(container.textContent).not.toMatch(/yours|you\b|\(you\)/i);
});
