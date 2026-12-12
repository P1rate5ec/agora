"use client";
import { useCallback, useEffect, useRef } from "react";

/** Calls `onLoadMore` when a sentinel element comes near the viewport (IntersectionObserver). Attach the returned
 * callback ref to an element after the last item: `<div ref={sentinel} />`. Nothing fires while `loading` or when
 * `hasMore` is false. Without IntersectionObserver (old browsers) nothing fires: keep a "Load more" button too. */
export function useInfiniteScroll({ onLoadMore, hasMore, loading = false, rootMargin = "600px 0px" }: {
  onLoadMore: () => void; hasMore: boolean; loading?: boolean; rootMargin?: string;
}): (el: Element | null) => void {
  const latest = useRef({ onLoadMore, hasMore, loading });
  useEffect(() => { latest.current = { onLoadMore, hasMore, loading }; });
  const observer = useRef<IntersectionObserver | null>(null);
  const node = useRef<Element | null>(null);

  const ref = useCallback((el: Element | null) => {
    observer.current?.disconnect();
    observer.current = null;
    node.current = el;
    if (!el || typeof IntersectionObserver === "undefined") return;
    observer.current = new IntersectionObserver((entries) => {
      const l = latest.current;
      if (entries.some((e) => e.isIntersecting) && l.hasMore && !l.loading) l.onLoadMore();
    }, { rootMargin });
    observer.current.observe(el);
  }, [rootMargin]);

  // When a page finishes loading and the sentinel is still on screen, the observer does not fire again by itself:
  // re-observe so a short first page keeps filling the screen.
  useEffect(() => {
    if (loading || !hasMore || !node.current || !observer.current) return;
    observer.current.unobserve(node.current);
    observer.current.observe(node.current);
  }, [loading, hasMore]);

  useEffect(() => () => observer.current?.disconnect(), []);
  return ref;
}
