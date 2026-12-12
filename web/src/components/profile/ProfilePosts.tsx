"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { profile } from "@/lib/api/profile";
import type { FeedStatus } from "@/lib/api/feed";
import { ApiError } from "@/lib/api/http";
import { PostCard } from "../feed/PostCard";
import { EmptyState, ErrorState, SectionHeading, Skeleton, useInfiniteScroll } from "../kit";

const PAGE = 20;

/** A member's posts on their profile (GET /feed/users/{id}/posts), newest first, read page by page as you scroll
 * (a "Load more" button stays for keyboards). Posts render with the feed's own PostCard. */
export function ProfilePosts({ userId, own, name }: { userId: string; own: boolean; name: string }) {
  const [items, setItems] = useState<FeedStatus[] | null>(null);
  const [next, setNext] = useState<string | null>(null);
  const [linked, setLinked] = useState(true);
  const [muted, setMuted] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const gen = useRef(0);

  const load = useCallback(async (cursor: string | null) => {
    const g = gen.current;
    setLoading(true);
    setError(null);
    try {
      const page = await profile.posts(userId, { limit: PAGE, maxId: cursor });
      if (g !== gen.current) return;
      setItems((cur) => {
        const prev = cursor ? cur ?? [] : [];
        const seen = new Set(prev.map((s) => s.id));
        return [...prev, ...page.items.filter((s) => !seen.has(s.id))];
      });
      setNext(page.next_max_id);
      setLinked(page.feed_linked);
      setMuted(page.muted);
    } catch (e) {
      if (g !== gen.current) return;
      if (e instanceof ApiError && e.status === 404) { setItems([]); setNext(null); }
      else setError(e instanceof Error ? e.message : "Could not load posts.");
    } finally {
      if (g === gen.current) setLoading(false);
    }
  }, [userId]);

  useEffect(() => {
    gen.current += 1;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the first page is fetched when the member changes
    void load(null);
  }, [load]);

  const sentinel = useInfiniteScroll({ onLoadMore: () => void load(next), hasMore: !!next && !error, loading });
  const drop = (id: string) => setItems((cur) => cur?.filter((s) => s.id !== id) ?? cur);
  const dropAuthor = (uid: string, blocked: boolean) => { if (blocked) setItems((cur) => cur?.filter((s) => s.author?.user_id !== uid) ?? cur); };

  let body;
  if (items === null) body = error ? <ErrorState message={error} onRetry={() => void load(null)} /> : <Skeleton variant="post" count={2} />;
  else if (muted) body = <EmptyState compact glyph="quiet" title={`You muted ${name}`} text="Their posts are hidden from you. Unmute them from Settings > Safety." actions={[{ label: "Open Safety settings", href: "/settings/safety" }]} />;
  else if (items.length === 0 && own && !linked) body = <EmptyState compact glyph="voice" title="Your feed is not connected" text="Connect your feed to post and to see your posts here." actions={[{ label: "Connect your feed", href: "/settings/account" }]} />;
  else if (items.length === 0) {
    body = own ? <EmptyState compact glyph="voice" title="No posts yet" text="What you post on Home shows here." actions={[{ label: "Write a post", href: "/home" }]} />
      : <EmptyState compact glyph="voice" title="No posts yet" text={`${name} has not posted anything you can see.`} />;
  } else {
    body = (
      <>
        <div className="pv-feed">
          {items.map((s) => <PostCard key={s.id} s={s} onRemoved={drop} onBlocked={dropAuthor} />)}
        </div>
        {error && <ErrorState compact message={error} onRetry={() => void load(next)} />}
        {next && !error && (
          <div className="pv-more-wrap">
            <div ref={sentinel} aria-hidden="true" />
            {loading ? <Skeleton variant="post" count={1} />
              : <button type="button" className="btn btn-ghost" onClick={() => void load(next)}>Load more posts</button>}
          </div>
        )}
      </>
    );
  }
  return (
    <section className="pv-section" aria-labelledby="pv-posts">
      <SectionHeading id="pv-posts" glyph="voice">Posts</SectionHeading>
      {body}
    </section>
  );
}
