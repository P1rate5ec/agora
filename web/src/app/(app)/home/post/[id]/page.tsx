"use client";
import Link from "next/link";
import { useState } from "react";
import { useParams } from "next/navigation";
import { feed } from "@/lib/api/feed";
import type { FeedStatus } from "@/lib/api/feed";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/ui";
import { EmptyState, ErrorState, PullToRefresh } from "@/components/kit";
import { PostCard } from "@/components/feed/PostCard";
import { ReplySheet } from "@/components/feed/PostSheets";
import { FeedSkeleton, OfflineNote } from "@/components/feed/FeedList";
import { useReloadPromise } from "@/components/feed/hooks";
import { useT } from "@/lib/i18n";
import { Glyph } from "@/components/Glyph";
import { FeedLinkCard } from "@/components/FeedLink";
import { useFeedPaused } from "@/lib/feed/reconnect";
import "@/styles/home.css";

const MAX_DEPTH = 3;

/** One post with the conversation around it: the posts it answers above (joined by a thread line), the post itself,
 * then the replies, threaded and indented with a thin rail (deeper levels stay at the last indent). */
export default function PostPage() {
  const t = useT();
  const params = useParams<{ id: string }>();
  const id = decodeURIComponent(String(params?.id ?? ""));
  const th = useApi(() => feed.thread(id), [id]);
  const refresh = useReloadPromise(th);
  const [replying, setReplying] = useState(false);
  const d = th.data;
  const paused = useFeedPaused();
  const name = d?.status.author?.display_name ?? t("post.someone");
  return (
    <>
      <PageHeader title={t("post.threadTitle")} subtitle={t("post.threadSubtitle")} />
      <p className="thr-back"><Link href="/home">← {t("post.backHome")}</Link></p>
      <OfflineNote />
      {th.error && !d && paused ? <FeedLinkCard unavailable />
        : th.error && !d ? <ErrorState message={th.error} onRetry={th.reload} retryLabel={t("post.retry")} />
        : !d ? <FeedSkeleton n={2} /> : (
        <PullToRefresh onRefresh={refresh} refreshingLabel={t("feed.refreshing")}>
          <div className="thr" key={d.status.id}>
            {d.ancestors.length > 0 && (
              <section aria-label={t("post.earlier")} className="thr-up">
                {d.ancestors.map((s) => <PostCard key={s.id} s={s} rail />)}
              </section>
            )}
            <PostCard s={d.status} detail onReplied={th.reload} />
            <button type="button" className="thr-prompt press" onClick={() => setReplying(true)} aria-haspopup="dialog">
              <Glyph k="answer" />
              <span>{t("feed.reply.prompt")}</span>
            </button>
            <ReplySheet open={replying} onClose={() => setReplying(false)} s={d.status} name={name} onPosted={() => th.reload()} />
            <section aria-label={t("post.replies")} className="thr-down">
              {d.descendants.length === 0
                ? <EmptyState compact glyph="answer" title={t("post.noReplies")} />
                : <Replies parent={d.status.id} all={d.descendants} depth={0} onReplied={th.reload} />}
            </section>
          </div>
        </PullToRefresh>
      )}
    </>
  );
}

function Replies({ parent, all, depth, onReplied }: { parent: string; all: FeedStatus[]; depth: number; onReplied: () => void }) {
  const known = new Set(all.map((s) => s.id));
  // Children of this post; at the top level also any reply whose parent is not in the list (so nothing is lost).
  const kids = all.filter((s) => s.in_reply_to_id === parent || (depth === 0 && (!s.in_reply_to_id || !known.has(s.in_reply_to_id))));
  if (kids.length === 0) return null;
  return (
    <ul className={`thr-list${depth > 0 ? " thr-nested" : ""}`}>
      {kids.map((s) => (
        <li key={s.id}>
          <PostCard s={s} onReplied={onReplied} />
          {depth + 1 < MAX_DEPTH
            ? <Replies parent={s.id} all={all} depth={depth + 1} onReplied={onReplied} />
            : <Flat parent={s.id} all={all} onReplied={onReplied} />}
        </li>
      ))}
    </ul>
  );
}

/** Past the deepest indent: every further reply in order, at the same level. */
function Flat({ parent, all, onReplied }: { parent: string; all: FeedStatus[]; onReplied: () => void }) {
  const out: FeedStatus[] = [];
  const walk = (p: string) => all.filter((s) => s.in_reply_to_id === p).forEach((s) => { out.push(s); walk(s.id); });
  walk(parent);
  if (out.length === 0) return null;
  return <ul className="thr-list thr-nested">{out.map((s) => <li key={s.id}><PostCard s={s} onReplied={onReplied} /></li>)}</ul>;
}
