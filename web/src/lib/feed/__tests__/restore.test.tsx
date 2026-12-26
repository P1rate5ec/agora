import { act, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { http, setMockMode } from "@/lib/api/http";
import { usePagedFeed, type FetchPage } from "@/lib/feed/paging";

const page = (id: string) => ({ items: [{ id }], next_max_id: null }) as never;

function List({ load }: { load: FetchPage }) {
  const f = usePagedFeed(load, [], { keepAs: "test.list" });
  return <p>{f.data?.items.map((s) => s.id).join() ?? "loading"}</p>;
}

describe("Back to a list", () => {
  afterEach(() => { setMockMode(null); vi.unstubAllGlobals(); });

  it("shows what was there, without asking again; a tap or anything sent loads afresh", async () => {
    const load = vi.fn<FetchPage>().mockResolvedValue(page("first"));
    const first = render(<List load={load} />);
    await screen.findByText("first");
    first.unmount();

    window.dispatchEvent(new PopStateEvent("popstate"));
    const back = render(<List load={load} />);
    expect(screen.getByText("first")).toBeInTheDocument();
    expect(load).toHaveBeenCalledTimes(1);
    back.unmount();

    setMockMode(false);
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 200 })));
    await act(async () => { await http.post("/anything"); });
    load.mockResolvedValue(page("second"));
    window.dispatchEvent(new PopStateEvent("popstate"));
    render(<List load={load} />);
    await screen.findByText("second");
    expect(load).toHaveBeenCalledTimes(2);
  });
});
