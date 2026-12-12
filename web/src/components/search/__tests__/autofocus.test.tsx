// Design review D2: /search and /questions/ask focused their field on arrival on phones too (the keyboard opened).
import { afterEach, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { SearchField } from "../SearchField";
import { AskForm } from "@/components/questions/AskForm";

function pointer(fine: boolean) {
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: fine && q.includes("hover: hover"), media: q, addEventListener() {}, removeEventListener() {},
    addListener() {}, removeListener() {}, onchange: null, dispatchEvent: () => false }));
}
afterEach(() => { vi.unstubAllGlobals(); });

const field = () => <SearchField value="" onChange={() => {}} onSubmit={() => {}} onClear={() => {}} autoFocus />;

it("focuses the search field with a mouse or trackpad", () => {
  pointer(true);
  render(field());
  expect(screen.getByRole("searchbox", { name: "Search Agora" })).toHaveFocus();
});

it("does not focus it on a touch screen (no keyboard on arrival)", () => {
  pointer(false);
  render(field());
  expect(screen.getByRole("searchbox", { name: "Search Agora" })).not.toHaveFocus();
});

it("the ask form follows the same rule", () => {
  pointer(false);
  const { unmount } = render(<AskForm onSaved={() => {}} />);
  expect(screen.getByLabelText("Question")).not.toHaveFocus();
  unmount();
  pointer(true);
  render(<AskForm onSaved={() => {}} />);
  expect(screen.getByLabelText("Question")).toHaveFocus();
});
