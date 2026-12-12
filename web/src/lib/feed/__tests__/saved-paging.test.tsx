// Review C2: the Saved tab sent no cursor and a server that keeps answering the same cursor looped forever.
import { render, act, screen } from "@testing-library/react";
import { vi } from "vitest";

const calls: { path: string; q: Record<string, unknown> }[] = [];
vi.mock("@/lib/api/http", async (orig) => {
  const real = await orig<typeof import("@/lib/api/http")>();
  return { ...real, http: { ...real.http, get: async (path: string, q: Record<string, unknown>) => {
    calls.push({ path, q });
    await new Promise((r) => setTimeout(r, 20));
    const items = Array.from({ length: 40 }, (_, i) => ({ id: `s${i}`, created_at: "2026-01-01T00:00:00Z" }));
    return { items, feed_linked: true, next_max_id: "B40" };
  } } };
});

import { feed } from "@/lib/api/feed";
import { usePagedFeed } from "@/lib/feed/paging";
import { useInfiniteScroll } from "@/components/kit/useInfiniteScroll";

class FakeIO {
  cb: (e: { isIntersecting: boolean }[]) => void;
  constructor(cb: (e: { isIntersecting: boolean }[]) => void) { this.cb = cb; }
  // A sentinel that stays on screen: observing reports it intersecting at once (as browsers do).
  observe() { const cb = this.cb; queueMicrotask(() => cb([{ isIntersecting: true }])); }
  unobserve() {}
  disconnect() {}
}
vi.stubGlobal("IntersectionObserver", FakeIO);

function Saved() {
  const s = usePagedFeed((c) => feed.bookmarks(20, c), []);
  const ref = useInfiniteScroll({ onLoadMore: s.loadMore, hasMore: s.hasMore && !s.moreError, loading: s.loadingMore });
  return <div data-testid="saved" data-len={s.data?.items.length ?? 0} data-more={String(s.hasMore)}>{s.hasMore ? <div ref={ref} /> : null}</div>;
}

it("Saved pages with the cursor and stops when the cursor does not move", async () => {
  render(<Saved />);
  for (let i = 0; i < 100; i++) await act(async () => { await new Promise((r) => setTimeout(r, 5)); });
  expect(calls[0]).toEqual({ path: "/feed/bookmarks", q: { limit: 20, max_id: undefined } });
  expect(calls.some((c) => c.q.max_id === "B40")).toBe(true);
  expect(calls.length).toBe(2);
  expect(screen.getByTestId("saved").dataset.len).toBe("40");
  expect(screen.getByTestId("saved").dataset.more).toBe("false");
});

it("bookmarks keeps the limit inside the API's 1-50", () => {
  calls.length = 0;
  void feed.bookmarks(500, "x");
  expect(calls[0]?.q).toEqual({ limit: 50, max_id: "x" });
});
