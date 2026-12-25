import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { ideaMarket } from "@/lib/api/ideamarket";
import { setMockMode } from "@/lib/api/http";
import { IdeaForm, LegalNotice } from "../IdeaForm";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }), usePathname: () => "/", useSearchParams: () => new URLSearchParams() }));

function fetchSpy(payload: unknown = {}) {
  const f = vi.fn<(u: string, i?: RequestInit) => Promise<Response>>(async () => new Response(JSON.stringify(payload), { status: 200 }));
  vi.stubGlobal("fetch", f);
  return f;
}

describe("idea market API wire format", () => {
  beforeEach(() => setMockMode(false));
  afterEach(() => { setMockMode(null); vi.unstubAllGlobals(); });
  it("idea market: mine filter, interest and match actions", async () => {
    const f = fetchSpy({ items: [] });
    await ideaMarket.list({ field: "bio", mine: true });
    await ideaMarket.interest("i1", "I can");
    await ideaMarket.sign("m1", "abc");
    expect(f.mock.calls[0]![0]).toMatch(/\/v1\/ideamarket\/ideas\?field=bio&mine=1$/);
    expect(f.mock.calls[1]![0]).toMatch(/\/ideamarket\/ideas\/i1\/interest$/);
    expect(JSON.parse(String(f.mock.calls[1]![1]!.body))).toEqual({ pitch: "I can" });
    expect(f.mock.calls[2]![0]).toMatch(/\/ideamarket\/matches\/m1\/sign$/);
  });
  it("idea market: deal, decline, withdraw, score, match get", async () => {
    const f = fetchSpy({});
    await ideaMarket.interest("i1", "I can");
    await ideaMarket.deal("m1");
    await ideaMarket.decline("m1");
    await ideaMarket.withdraw("i1");
    await ideaMarket.score("i1", { novelty: 4, specificity: 3, feasibility: 5 });
    await ideaMarket.priorArt("i1");
    await ideaMarket.match("m 1");
    const body = (n: number) => JSON.parse(String(f.mock.calls[n]![1]!.body));
    expect(body(0)).toEqual({ pitch: "I can" });
    expect(f.mock.calls[1]![0]).toMatch(/\/matches\/m1\/deal$/);
    expect(f.mock.calls[2]![0]).toMatch(/\/matches\/m1\/decline$/);
    expect(f.mock.calls[3]![0]).toMatch(/\/ideas\/i1\/withdraw$/);
    expect(body(4)).toEqual({ novelty: 4, specificity: 3, feasibility: 5 });
    expect(f.mock.calls[5]![0]).toMatch(/\/ideas\/i1\/prior-art$/);
    expect(f.mock.calls[6]![0]).toMatch(/\/matches\/m%201$/);
  });
});

describe("idea market rendering", () => {
  it("idea form states sealed text, default terms and legal notice", () => {
    render(<IdeaForm onDone={() => {}} />);
    expect(screen.getByText(/only after you have both signed/i)).toBeInTheDocument();
    expect(screen.getByLabelText("Share, in %")).toHaveValue("5");
    expect(screen.getByLabelText("For how many years")).toHaveValue("5");
    expect(screen.getByText(/not legal advice/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Seal and keep private" })).toBeEnabled();
  });
  it("legal notice text", () => {
    render(<LegalNotice />);
    expect(screen.getByRole("note")).toHaveTextContent("Ideas alone are generally not legally protectable. This is not legal advice.");
  });
});
