"use client";
import { useEffect, useRef, useState, type ReactNode } from "react";
import type { FeedStatus, Timeline } from "@/lib/api/feed";
import type { ApiState } from "@/lib/useApi";
import { useT } from "@/lib/i18n";
import { markSeen } from "@/lib/feed/seen";
import { ErrorState, Skeleton } from "@/components/kit";
import { Glyph } from "@/components/Glyph";
import { PostCard } from "./PostCard";

/** True while the browser says it is offline. */
export function useOnline(): boolean {
  const [online, setOnline] = useState(true);
  useEffect(() => {
    const sync = () => setOnline(navigator.onLine);
    sync();
    window.addEventListener("online", sync);
    window.addEventListener("offline", sync);
    return () => { window.removeEventListener("online", sync); window.removeEventListener("offline", sync); };
  }, []);
  return online;
}

export function OfflineNote() {
  const t = useT();
  const online = useOnline();
  if (online) return null;
  return <p role="status" className="alert small">{t("post.offline")}</p>;
}

/** Placeholder posts while a list loads (announced once, not per card). */
export function FeedSkeleton({ n = 3 }: { n?: number }) {
  const t = useT();
  return <Skeleton variant="post" count={n} label={t("post.loading")} />;
}

/** Notes that a For you post was on screen for a moment, in this browser tab only (lib/feed/seen.ts), so the next
 * For you load can rank it lower. Nothing is sent when it happens. */
function SeenMark({ id, children }: { id: string; children: ReactNode }) {
  const ref = useRef<HTMLLIElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof IntersectionObserver === "undefined") return;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const io = new IntersectionObserver(([e]) => {
      if (e?.isIntersecting && !timer) timer = setTimeout(() => { markSeen(id); io.disconnect(); }, 1500);
      else if (!e?.isIntersecting && timer) { clearTimeout(timer); timer = null; }
    }, { threshold: 0.6 });
    io.observe(el);
    return () => { io.disconnect(); if (timer) clearTimeout(timer); };
  }, [id]);
  return <li ref={ref}>{children}</li>;
}

/** A timeline with loading (skeleton posts), empty (a designed state with actions), error-with-retry states and a calm
 * end marker. Removing your own post, or blocking its author, takes it out of the list. */
export function FeedList({ state, emptyState, onReplied, fresh = [], trackSeen = false, footer }: {
  state: ApiState<Timeline>;
  emptyState: ReactNode;
  onReplied?: () => void;
  /** For you: remember (in this tab only) which posts were shown. */
  trackSeen?: boolean;
  /** Posts you just wrote, shown on top until the timeline itself includes them (the engine adds them a moment later). */
  fresh?: FeedStatus[];
  /** Shown after the end marker (e.g. suggestions on phones). */
  footer?: ReactNode;
}) {
  const t = useT();
  const [removed, setRemoved] = useState<Set<string>>(new Set());
  const [blocked, setBlocked] = useState<Set<string>>(new Set());
  if (state.error && !state.data) return <ErrorState message={state.error} onRetry={state.reload} retryLabel={t("post.retry")} />;
  if (state.loading && !state.data && fresh.length === 0) return <FeedSkeleton />;
  const loaded = state.data?.items ?? [];
  const known = new Set(loaded.map((s) => s.id));
  const freshIds = new Set(fresh.map((s) => s.id));
  const items = [...fresh.filter((s) => !known.has(s.id)), ...loaded]
    .filter((s: FeedStatus) => !removed.has(s.id) && !(s.author && blocked.has(s.author.user_id)));
  if (items.length === 0) return <>{emptyState}{footer}</>;
  const onBlocked = (uid: string, on: boolean) => setBlocked((b) => {
    const n = new Set(b);
    if (on) n.add(uid); else n.delete(uid);
    return n;
  });
  return (
    <>
      {state.error && <ErrorState compact message={state.error} onRetry={state.reload} retryLabel={t("post.retry")} />}
      <ul className="feed-list">
        {items.map((s) => {
          const k = s.timeline_id ?? s.id;
          const card = <PostCard s={s} onReplied={onReplied} fresh={freshIds.has(s.id)} onBlocked={onBlocked}
            onRemoved={(id) => setRemoved((r) => new Set(r).add(id))} />;
          return trackSeen ? <SeenMark key={k} id={s.id}>{card}</SeenMark> : <li key={k}>{card}</li>;
        })}
      </ul>
      <div className="feed-end" role="note">
        <Glyph k="done" className="feed-end-glyph" />
        <p className="feed-end-title">{t("common.empty.caughtUp")}</p>
        <p className="feed-end-text">{t("feed.caughtUpText")}</p>
      </div>
      {footer}
    </>
  );
}
