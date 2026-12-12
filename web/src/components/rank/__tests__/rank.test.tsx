import { readFileSync } from "node:fs";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { CosmicBadge, rankName, stepParts } from "../CosmicBadge";
import { RankFlair } from "../RankFlair";
import { AVATAR_COLORS, AVATAR_DEFAULT, AvatarArt } from "../../avatar/AvatarArt";
import { AvatarBuilder } from "../../avatar/AvatarBuilder";
import mockCatalogue from "@/lib/api/mock/avatarCatalogue.json";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/profile/avatar", useSearchParams: () => new URLSearchParams() }));
beforeEach(() => { setMockMode(true); resetMock(); });

describe("cosmic ladder badges", () => {
  it("maps 25 steps to tier and level", () => {
    expect(stepParts(1)).toEqual([0, 0]);
    expect(stepParts(25)).toEqual([4, 4]);
    expect(rankName(9)).toBe("Encyclopedist · Axiom");
    expect(rankName(99)).toBe("Bombadil · Parallax");
  });
  it("adds one orbit ring per level and drops rings in the tiny cut", () => {
    const rings = (step: number, size = 48) => render(<CosmicBadge step={step} size={size} />).container.querySelectorAll("svg > circle").length;
    expect([1, 2, 3, 4, 5].map((s) => rings(s))).toEqual([0, 1, 2, 3, 4]);
    expect(rings(5, 24)).toBe(0);
  });
  it("names itself for screen readers unless the name is written beside it", () => {
    render(<CosmicBadge step={13} />);
    expect(screen.getByRole("img", { name: "Psychohistorian · Baxter" })).toBeInTheDocument();
    const { container } = render(<CosmicBadge step={13} label="" size={20} />);
    expect(container.querySelector("svg")?.getAttribute("aria-hidden")).toBe("true");
  });
  it("flair shows tier and level, and nothing when hidden", () => {
    const { rerender } = render(<RankFlair flair={{ tier: "Scholar", level: "Axiom", step: 4, name: "Scholar · Axiom" }} />);
    expect(screen.getByText(/Scholar · Axiom/)).toBeInTheDocument();
    rerender(<RankFlair flair={null} />);
    expect(screen.queryByText(/Scholar/)).toBeNull();
  });
  it("flair loads by user id in batches (mock API)", async () => {
    render(<><RankFlair userId="u_lin" /><RankFlair userId="u_sofia" /></>);
    await waitFor(() => expect(screen.getByText(/Encyclopedist · Rama/)).toBeInTheDocument());
    expect(screen.queryAllByText(/Scholar/)).toHaveLength(0);  // u_sofia hides her rank
  });
});

describe("avatars", () => {
  it("web colours and the mock catalogue match the server catalogue", () => {
    const server = JSON.parse(readFileSync("../services/agora/modules/avatars/data/catalogue.json", "utf8"));
    expect(mockCatalogue).toEqual(server);
    for (const slot of server.slots) {
      for (const o of slot.options) if (o.color) expect(AVATAR_COLORS[slot.id]?.[o.id]).toBe(o.color);
    }
    expect(AVATAR_DEFAULT).toEqual(server.default);
  });
  it("draws every option without crashing", () => {
    for (const slot of mockCatalogue.slots) {
      for (const o of slot.options) render(<AvatarArt spec={{ [slot.id]: o.id }} size={32} />);
    }
  });
  it("builder previews, saves and shows locked sky objects", async () => {
    const user = userEvent.setup();
    render(<AvatarBuilder />);
    await screen.findByRole("img", { name: "Your avatar preview" });
    await user.click(screen.getByRole("tab", { name: "Sky object" }));
    expect(screen.getByRole("radio", { name: /Galaxy/ })).toBeDisabled();
    await user.click(screen.getByRole("tab", { name: "Hair" }));
    await user.click(screen.getByRole("radio", { name: /Curly/ }));
    await user.click(screen.getByRole("button", { name: "Save avatar" }));
    expect(await screen.findByText(/Avatar saved/)).toBeInTheDocument();
  });
});
