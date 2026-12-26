import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { raceradar } from "@/lib/api/raceradar";
import { features, fingerprint } from "@/lib/raceradar/fingerprint";
import { axeViolations } from "@/test/axe";
import { RaceRadar } from "../RaceRadar";

let query = "";
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/race-radar",
  useSearchParams: () => new URLSearchParams(query) }));
beforeEach(() => { vi.restoreAllMocks(); setMockMode(true); resetMock(); query = ""; });

const ABSTRACT = "We study partial pooling in hierarchical models for sparse ecological counts, comparing shrinkage priors, " +
  "posterior predictive checks, simulation calibration, sampler diagnostics, field surveys, detection probability, " +
  "occupancy estimates and forecasting skill across many monitoring sites and seasons.";

describe("browser fingerprint", () => {
  it("is the same as the Python reference (services/agora/modules/raceradar/client.py)", async () => {
    const f = await fingerprint(["We propose Sparse mixture-of-experts routing: the C++ model, with our Équipe data (v2.1).", "protein folding"]);
    expect(f.keyword_hashes).toHaveLength(10);
    expect(f.keyword_hashes[0]).toBe("01db5844d9cb0f7c30e84805e4319c74e0509110a6cd0faea42bdf8dda2dcecd");
    expect(f.keyword_hashes.at(-1)).toBe("a4be2d8bc0acc5b12f6d4f43b1f2f83a4be1cac07d5dffe5d0cdf90eccbf2f23");
    expect(f.phrase_hashes).toHaveLength(8);
    expect(f.phrase_hashes[0]).toBe("1e0b3ef5f7ea01be9fed2dd10a174f753ed5a3e645210b93eceab984aca4ea6d");
  });
  it("never pairs words across the title, abstract and keywords", () => {
    expect(features(["alpha beta", "gamma"]).pairs).toEqual(["alpha beta"]);
  });
});

describe("Race Radar", () => {
  it("shows alerts with the preprint and why, and sets one aside", async () => {
    const dismiss = vi.spyOn(raceradar, "dismiss");
    const user = userEvent.setup();
    const { container } = render(<RaceRadar />);
    const link = await screen.findByRole("link", { name: /Partial pooling/ });
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(within(screen.getByRole("list", { name: "Shared words" })).getByText("pooling")).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Not relevant" }));
    expect(dismiss).toHaveBeenCalledWith("al_1", true);
    expect(await screen.findByText("No alerts")).toBeInTheDocument();
  });

  it("asks before agreeing to a match", async () => {
    query = "tab=overlaps";
    const consent = vi.spyOn(raceradar, "consent");
    const user = userEvent.setup();
    const { container } = render(<RaceRadar />);
    await user.click(await screen.findByRole("button", { name: "Agree to share our name" }));
    expect(consent).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Yes, agree" }));
    expect(consent).toHaveBeenCalledWith("g_bayes", "ov_1", true);
    expect(await screen.findByText(/Nothing is shown unless they agree too/)).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
  });

  it("sends codes, never the draft's words, and only when the draft is long enough", async () => {
    query = "tab=drafts";
    const add = vi.spyOn(raceradar, "add");
    const user = userEvent.setup();
    const { container } = render(<RaceRadar />);
    const abstract = await screen.findByLabelText("Abstract or description");
    const submit = screen.getByRole("button", { name: "Add draft" });
    await user.click(screen.getByLabelText("Statistical methods"));
    await user.type(abstract, "too short");
    expect(submit).toBeDisabled();
    await user.clear(abstract);
    await user.click(abstract);
    await user.paste(ABSTRACT);
    expect(await axeViolations(container)).toEqual([]);
    await user.click(submit);
    await vi.waitFor(() => expect(add).toHaveBeenCalled());
    expect(JSON.stringify(add.mock.calls[0])).not.toMatch(/pooling|hierarchical/);
    expect(add.mock.calls[0]![1].categories).toEqual(["stat.ME"]);
  });

  it("says when a draft or an alert was lost to a changed server secret", async () => {
    query = "tab=drafts";
    const drafts = await raceradar.drafts("g_bayes");
    vi.spyOn(raceradar, "drafts").mockResolvedValue(drafts.map((d) => ({ ...d, label: "", needs_adding_again: true })));
    const got = await raceradar.alerts("g_bayes");
    vi.spyOn(raceradar, "alerts").mockResolvedValue({ ...got, alerts: got.alerts.map((a) => ({ ...a, unreadable: true, label: "An alert that can no longer be read", why: [], paper: { url: null } })) });
    const r = render(<RaceRadar />);
    expect(await screen.findByText(/Delete it and add it again below/)).toBeInTheDocument();
    query = "tab=alerts";
    r.rerender(<RaceRadar />);
    expect(await screen.findByText(/its details are gone/)).toBeInTheDocument();
    expect(await axeViolations(r.container)).toEqual([]);
  });

  it("shows more matches when there is another page", async () => {
    query = "tab=overlaps";
    const [m] = await raceradar.matches("g_bayes");
    const all = Array.from({ length: 23 }, (_, i) => ({ ...m!, id: `ov_${i}`, draft_label: `Draft ${i}` }));
    const matches = vi.spyOn(raceradar, "matches").mockImplementation(async (_g, offset = 0, limit = 20) => all.slice(offset, offset + limit));
    const user = userEvent.setup();
    render(<RaceRadar />);
    await user.click(await screen.findByRole("button", { name: "Show more" }));
    expect(await screen.findByText("Draft 22")).toBeInTheDocument();
    expect(screen.getByText("Draft 0")).toBeInTheDocument();
    expect(matches).toHaveBeenLastCalledWith("g_bayes", 20, 20);
    expect(screen.queryByRole("button", { name: "Show more" })).not.toBeInTheDocument();
  });

  it("lets only admins add and delete", async () => {
    query = "tab=drafts&group=g_plankton";
    render(<RaceRadar />);
    expect(await screen.findByText("Only group admins add or delete drafts.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add draft" })).not.toBeInTheDocument();
  });
});
