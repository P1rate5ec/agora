"use client";
import { formatAbsolute } from "@/lib/format";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { feed } from "@/lib/api/feed";
import type { FeedStatus } from "@/lib/api/feed";
import { moderation } from "@/lib/api/moderation";
import { useT } from "@/lib/i18n";
import { Avatar, IconButton, MoreIcon, pop, toast } from "@/components/kit";
import { CodeText } from "@/components/CodeBlock";
import { RankFlair } from "@/components/rank/RankFlair";
import { Glyph } from "@/components/Glyph";
import { LessNote, WhyThisPost } from "./WhyThisPost";
import { PostMedia } from "./PostMedia";
import { PostMenu } from "./PostMenu";
import { ReplySheet, RepostSheet } from "./PostSheets";
import { shortAgo, usePostState } from "./usePostState";
import "@/styles/home.css";

/** A feed post as returned by /v1/feed (plain text, never rendered as HTML; ``` fences and `inline` show as code).
 * Avatar, name, rank and time on one header row; content warning folds the body; icon actions with counts and an
 * overflow menu for everything else. Like and save are optimistic; repost asks first; undo where the API allows. */
export function PostCard({ s: initial, onRemoved, onReplied, onBlocked, detail = false, fresh = false, rail = false }: {
  s: FeedStatus;
  onRemoved?: (id: string) => void;
  onReplied?: (statusId: string) => void;
  /** The author was blocked (true) or unblocked again with Undo (false): the list hides or shows their posts. */
  onBlocked?: (userId: string, blocked: boolean) => void;
  /** On the post's own page: bigger text, no "open conversation", and the content warning starts open. */
  detail?: boolean;
  /** Just written: fades in. */
  fresh?: boolean;
  /** Draw the thread line under the avatar (the post above the one being read). */
  rail?: boolean;
}) {
  const t = useT();
  const router = useRouter();
  const { s, setS, pending, set } = usePostState(initial);
  const [open, setOpen] = useState(detail || !initial.spoiler_text);
  const [sheet, setSheet] = useState<"menu" | "reply" | "repost" | null>(null);
  const [reported, setReported] = useState(false);
  // For you feedback given on this card ("less" folds the card into a note with Undo).
  const [feedback, setFeedback] = useState<"less" | "more" | null>(null);
  const likeRef = useRef<HTMLButtonElement>(null);
  const saveRef = useRef<HTMLButtonElement>(null);
  const name = s.author?.display_name ?? t("post.someone");
  const canRepost = (s.visibility ?? "public") === "public" || s.visibility === "unlisted";
  const threadHref = `/home/post/${encodeURIComponent(s.id)}`;
  const profileHref = s.author ? `/profile/${encodeURIComponent(s.author.user_id)}` : null;

  async function like() {
    if (!s.favourited) pop(likeRef.current);
    await set("like", !s.favourited);
  }
  async function save() {
    const on = !s.bookmarked;
    if (on) pop(saveRef.current);
    if (!(await set("bookmark", on))) return;
    toast.undo(on ? t("feed.savedToast") : t("feed.unsavedToast"), () => void set("bookmark", !on), t("feed.undo"));
  }
  async function repost(on: boolean) {
    if (!(await set("repost", on))) return;
    toast.undo(on ? t("feed.reposted") : t("feed.unreposted"), () => void set("repost", !on), t("feed.undo"));
  }
  async function discuss() {
    try {
      const g = await feed.discuss(s.id);
      const id = g.group_id ?? g.id;
      if (id) router.push(`/chats/${encodeURIComponent(id)}`);
    } catch (e) {
      toast({ message: e instanceof Error ? e.message : t("post.failed.discuss"), tone: "error" });
    }
  }
  async function block(): Promise<boolean> {
    const uid = s.author?.user_id;
    if (!uid) return false;
    try {
      await moderation.block(uid);
    } catch (e) {
      toast({ message: `${t("feed.block.failed", { name })} ${e instanceof Error ? e.message : ""}`.trim(), tone: "error" });
      return false;
    }
    onBlocked?.(uid, true);
    toast.undo(t("feed.block.done", { name }), () => {
      moderation.unblock(uid).then(() => onBlocked?.(uid, false),
        () => toast({ message: t("feed.unblock.failed", { name }), tone: "error" }));
    }, t("feed.undo"));
    return true;
  }
  async function remove(): Promise<boolean> {
    try {
      await feed.remove(s.id);
    } catch (e) {
      toast({ message: e instanceof Error ? e.message : t("post.failed.delete"), tone: "error" });
      return false;
    }
    toast({ message: t("feed.deleted"), tone: "success" });
    onRemoved?.(s.id);
    return true;
  }

  if (feedback === "less") return <LessNote statusId={s.id} onUndo={() => setFeedback(null)} />;
  const replies = s.replies ?? 0, likes = s.favourites ?? 0, reposts = s.reblogs ?? 0;
  const avatar = <Avatar name={name} userId={s.author?.user_id} size="md" />;
  return (
    <article className={`pc${detail ? " pc-detail" : ""}${fresh ? " kit-fade-in" : ""}${rail ? " pc-railed" : ""}`} aria-labelledby={`p-${s.id}-who`}>
      {(s.boosted_by || s.timeline_id) && (
        <p className="pc-context"><Glyph k="again" />{t("post.repostedBy", { name: s.boosted_by?.display_name ?? t("post.someone") })}</p>
      )}
      {s.in_reply_to_id && !detail && !rail && (
        <p className="pc-context pc-context-reply"><Glyph k="answer" />
          <Link href={`/home/post/${encodeURIComponent(s.in_reply_to_id)}`}>{t("post.inReply")}</Link></p>
      )}
      <div className="pc-grid">
        <div className="pc-side">
          {profileHref ? <Link href={profileHref} tabIndex={-1} aria-hidden="true" className="pc-avatar">{avatar}</Link> : avatar}
          {rail && <span className="pc-rail" aria-hidden="true" />}
        </div>
        <div className="pc-main">
          <header className="pc-head">
            <span className="pc-who" id={`p-${s.id}-who`}>
              <strong className="pc-name">{profileHref ? <Link href={profileHref}>{name}</Link> : name}</strong>
              {s.author && <RankFlair userId={s.author.user_id} />}
            </span>
            <span className="pc-meta">
              {s.in_network === false && <span className="pc-tag">{t("post.suggested")}</span>}
              {s.visibility && s.visibility !== "public" && <span className="pc-tag" title={t(`post.audHelp.${s.visibility}`)}>{t(`post.aud.${s.visibility}`)}</span>}
              {detail ? null
                : <Link className="pc-time" href={threadHref} title={formatAbsolute(s.created_at)}>
                  <time dateTime={s.created_at}>{shortAgo(s.created_at)}</time><span className="sr-only"> {t("post.openThread")}</span></Link>}
            </span>
          </header>
          {s.spoiler_text ? (
            <div className={`pc-cw${open ? " is-open" : ""}`}>
              <p className="pc-cw-text"><span className="pc-tag pc-tag-warn">{t("post.cwTag")}</span> {s.spoiler_text}</p>
              <button type="button" className="btn btn-sm" aria-expanded={open} aria-controls={`p-${s.id}-body`}
                onClick={() => setOpen((v) => !v)}>{open ? t("post.hide") : t("post.show")}</button>
            </div>
          ) : null}
          <div id={`p-${s.id}-body`} hidden={!open} className="pc-content">
            {s.text && <CodeText text={s.text} className="pc-body" />}
            {s.media && s.media.length > 0 && <PostMedia media={s.media} />}
          </div>
          {detail && <p className="pc-stamp"><time dateTime={s.created_at}>{formatAbsolute(s.created_at)}</time></p>}
          <div className="pc-acts" role="group" aria-label={t("post.actions")}>
            <IconButton icon="answer" className="pc-act pc-act-reply" label={`${t("post.reply")} ${replies}`} count={replies || undefined}
              aria-haspopup="dialog" onClick={() => setSheet("reply")} />
            <IconButton ref={likeRef} icon="star" className="pc-act pc-act-like" pressed={!!s.favourited} disabled={pending.has("like")}
              label={`${s.favourited ? t("post.liked") : t("post.like")} ${likes}`} count={likes || undefined} onClick={() => void like()} />
            <IconButton icon="again" className="pc-act pc-act-repost" pressed={!!s.reblogged}
              disabled={pending.has("repost") || (!canRepost && !s.reblogged)}
              {...(canRepost ? {} : { title: t("post.noRepost"), "aria-describedby": `p-${s.id}-norepost` })}
              label={`${s.reblogged ? t("post.reposted") : t("post.repost")} ${reposts}`} count={reposts || undefined}
              onClick={() => (s.reblogged ? void repost(false) : setSheet("repost"))} />
            <IconButton ref={saveRef} icon="shelf" className="pc-act pc-act-save" pressed={!!s.bookmarked} disabled={pending.has("bookmark")}
              label={s.bookmarked ? t("post.saved") : t("post.save")} title={t("post.bookmarkPrivate")} onClick={() => void save()} />
            <span className="pc-acts-gap" />
            <IconButton icon={MoreIcon} className="pc-act pc-act-more" label={t("feed.more")} aria-haspopup="dialog" onClick={() => setSheet("menu")} />
          </div>
          {s.why && !s.mine && !detail && <WhyThisPost statusId={s.id} why={s.why} name={name} feedback={feedback} onFeedback={setFeedback} />}
          {!canRepost && <span id={`p-${s.id}-norepost`} className="sr-only">{t("post.noRepost")}</span>}
          <p className="sr-only" aria-live="polite">{pending.size ? t("post.working") : ""}</p>
        </div>
      </div>
      <PostMenu open={sheet === "menu"} onClose={() => setSheet(null)} s={s} name={name} detail={detail} reported={reported}
        onDiscuss={() => void discuss()} onReported={(m) => { setReported(true); toast({ message: m, tone: "success" }); }}
        onBlock={block} onDelete={remove} />
      <RepostSheet open={sheet === "repost"} onClose={() => setSheet(null)} onConfirm={() => void repost(true)} />
      <ReplySheet open={sheet === "reply"} onClose={() => setSheet(null)} s={s} name={name}
        onPosted={(id) => { setS((x) => ({ ...x, replies: (x.replies ?? 0) + 1 })); onReplied?.(id); }} />
    </article>
  );
}
