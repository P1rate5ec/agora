"use client";
import { useState } from "react";
import type { FeedStatus } from "@/lib/api/feed";
import { useT } from "@/lib/i18n";
import { BottomSheet } from "@/components/kit";
import { Composer } from "./Composer";

/** "Repost to your followers?": a repost reaches other people, so it is confirmed first (and can be undone). */
export function RepostSheet({ open, onClose, onConfirm }: { open: boolean; onClose: () => void; onConfirm: () => void }) {
  const t = useT();
  return (
    <BottomSheet open={open} onClose={onClose} title={t("feed.repost.title")} width={440}
      footer={<>
        <button type="button" className="btn btn-ghost" onClick={onClose}>{t("post.cancel")}</button>
        <button type="button" className="btn btn-primary" onClick={() => { onClose(); onConfirm(); }}>{t("feed.repost.confirm")}</button>
      </>}>
      <p className="pmenu-ask">{t("feed.repost.text")}</p>
    </BottomSheet>
  );
}

/** Reply in a sheet: the post being answered on top (quietly), the composer below, Reply in the footer. */
export function ReplySheet({ open, onClose, s, name, onPosted }: {
  open: boolean; onClose: () => void; s: FeedStatus; name: string; onPosted: (id: string) => void;
}) {
  const t = useT();
  const [foot, setFoot] = useState<HTMLDivElement | null>(null);
  const excerpt = s.spoiler_text ? `${t("post.cwTag")}: ${s.spoiler_text}` : s.text;
  return (
    <BottomSheet open={open} onClose={onClose} title={t("post.replyHeading")} description={t("feed.reply.to", { name })} width={600}
      footer={<div ref={setFoot} className="cmp-foot" />}>
      {excerpt && <blockquote className="reply-quote">{excerpt.length > 280 ? `${excerpt.slice(0, 280)}…` : excerpt}</blockquote>}
      <Composer variant="sheet" actionsTarget={foot} replyTo={s.id} parentAudience={s.visibility} autoFocus
        onCancel={onClose} onPosted={(id) => { onClose(); onPosted(id); }} />
    </BottomSheet>
  );
}
