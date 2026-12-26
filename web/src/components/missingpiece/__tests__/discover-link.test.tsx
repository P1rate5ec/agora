import { beforeEach, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import DiscoverPage from "@/app/(app)/discover/page";
import { setMockMode } from "@/lib/api/http";
import { setMockFeatures } from "@/lib/api/mock/features";
import { resetMock } from "@/lib/api/mock/router";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/discover", useSearchParams: () => new URLSearchParams() }));
beforeEach(() => { setMockMode(true); resetMock(); });

it("Discover points to Missing Piece only while it is switched on", async () => {
  const off = render(<DiscoverPage />);
  await screen.findAllByRole("article");
  expect(screen.queryByText(/Stuck on something/)).toBeNull();
  off.unmount();
  setMockFeatures({ missingpiece: "labs" });
  render(<DiscoverPage />);
  expect(await screen.findByRole("link", { name: "Ask the people who can help" })).toHaveAttribute("href", "/missing-piece/new");
});
