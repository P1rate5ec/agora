"use client";
import { useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { feed } from "@/lib/api/feed";
import type { FeedStatus } from "@/lib/api/feed";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/ui";
import { Avatar, EmptyState, ErrorState, PullToRefresh, SectionHeading } from "@/components/kit";
import { useMyUserId } from "@/lib/feed/me";
import { PostCard } from "@/components/feed/PostCard";
import { ReplySheet } from "@/components/feed/PostSheets";
import { FeedSkeleton, OfflineNote } from "@/components/feed/FeedList";
import { useReloadPromise } from "@/components/feed/hooks";
import { useT } from "@/lib/i18n";
import { FeedLinkCard } from "@/components/FeedLink";
import { useFeedPaused } from "@/lib/feed/reconnect";
import "@/styles/home.css";

const MAX_DEPTH = 3;

/** One post with the conversation around it: the posts it answers above (joined by a thread line), the post itself
 * (larger, its full date under it), then the replies, threaded and indented with a thin rail (deeper levels stay at
 * the last indent), and a reply bar that stays at the bottom of the screen. The top bar carries ‹ Home and "Post". */
export default function PostPage() {
  const t = useT();
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const id = decodeURIComponent(String(params?.id ?? ""));
  const th = useApi(() => feed.thread(id), [id]);
  const refresh = useReloadPromise(th);
  const [replying, setReplying] = useState(false);
  const me = useMyUserId();
  const d = th.data;
  const paused = useFeedPaused();
  // The post itself deleted, or its author blocked: there is nothing left to show here. Anything else on the page: read
  // the conversation again.
  const away = () => router.replace("/home");
  const name = d?.status.author?.display_name ?? t("post.someone");
  // The count comes from the feed engine; the list leaves out replies from people you blocked or muted and replies not
  // shared with you. Say how many are not shown instead of contradicting the count (review M4).
  const shown = d?.descendants.length ?? 0;
  const hidden = Math.max(0, (d?.status.replies ?? 0) - shown);
  return (
    <>
      <PageHeader title={t("post.threadTitle")} back={{ href: "/home", label: t("nav./home") }} />
      <OfflineNote />
      {th.error && !d && paused ? <FeedLinkCard unavailable />
        : th.error && !d ? <ErrorState message={th.error} onRetry={th.reload} retryLabel={t("post.retry")} />
        : !d ? <FeedSkeleton n={2} /> : (
        <PullToRefresh onRefresh={refresh} refreshingLabel={t("feed.refreshing")}>
          <div className="thr" key={d.status.id}>
            {d.ancestors.length > 0 && (
              <section aria-label={t("post.earlier")} className="thr-up">
                {d.ancestors.map((s) => <PostCard key={s.id} s={s} rail onRemoved={th.reload} onBlocked={th.reload} />)}
              </section>
            )}
            <PostCard s={d.status} detail onReplied={th.reload} onRemoved={away} onBlocked={(_, blocked) => { if (blocked) away(); }} />
            <section aria-labelledby="thr-replies-h" className="thr-down">
              <SectionHeading glyph="answer" id="thr-replies-h">{t("post.replies")}</SectionHeading>
              {shown === 0
                ? (hidden > 0
                  ? <EmptyState compact glyph="answer" title={t("post.repliesHiddenAll")} text={t("post.repliesHiddenText")} />
                  : <EmptyState compact glyph="answer" title={t("post.noReplies")} text={t("post.noRepliesText")} />)
                : <Replies parent={d.status.id} all={d.descendants} depth={0} onReplied={th.reload} />}
              {shown > 0 && hidden > 0 && <p className="thr-hidden">{t("post.repliesHidden", { n: hidden })}</p>}
            </section>
            <div className="thr-compose">
              {me && <Avatar userId={me} name="" size="sm" />}
              <button type="button" className="thr-prompt press" onClick={() => setReplying(true)} aria-haspopup="dialog">
                {t("feed.reply.prompt")}
              </button>
            </div>
            <ReplySheet open={replying} onClose={() => setReplying(false)} s={d.status} name={name} onPosted={() => th.reload()} />
          </div>
        </PullToRefresh>
      )}
    </>
  );
}

function Replies({ parent, all, depth, onReplied }: { parent: string; all: FeedStatus[]; depth: number; /** Something here changed: read the conversation again. */ onReplied: () => void }) {
  const known = new Set(all.map((s) => s.id));
  // Children of this post; at the top level also any reply whose parent is not in the list (so nothing is lost).
  const kids = all.filter((s) => s.in_reply_to_id === parent || (depth === 0 && (!s.in_reply_to_id || !known.has(s.in_reply_to_id))));
  if (kids.length === 0) return null;
  return (
    <ul className={`thr-list${depth > 0 ? " thr-nested" : ""}`}>
      {kids.map((s) => (
        <li key={s.id}>
          <PostCard s={s} onReplied={onReplied} onRemoved={onReplied} onBlocked={onReplied} />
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
  return <ul className="thr-list thr-nested">{out.map((s) => <li key={s.id}><PostCard s={s} onReplied={onReplied} onRemoved={onReplied} onBlocked={onReplied} /></li>)}</ul>;
}
