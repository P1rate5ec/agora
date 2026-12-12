"use client";
import Link from "next/link";
import { useState, type ReactNode } from "react";
import type { FeedStatus } from "@/lib/api/feed";
import { useT } from "@/lib/i18n";
import { BottomSheet } from "@/components/kit";
import { Glyph } from "@/components/Glyph";
import type { GlyphName } from "@/lib/glyphs";
import { ReportPostForm } from "./ReportPost";

type View = "list" | "report" | "block" | "delete";

/** The post's overflow menu ("more"): Discuss, Conversation, Report, Block, Delete. A BottomSheet on phones, a dialog
 * on desktop. Report, Block and Delete open a second step inside the same sheet; nothing happens in one tap. */
export function PostMenu({ open, onClose, s, name, detail, reported, onDiscuss, onReported, onBlock, onDelete }: {
  open: boolean; onClose: () => void; s: FeedStatus; name: string; detail: boolean; reported: boolean;
  onDiscuss: () => void; onReported: (msg: string) => void;
  onBlock: () => Promise<boolean>; onDelete: () => Promise<boolean>;
}) {
  const t = useT();
  const [view, setView] = useState<View>("list");
  const [busy, setBusy] = useState(false);
  const close = () => { setView("list"); onClose(); };
  const threadHref = `/home/post/${encodeURIComponent(s.id)}`;

  async function run(fn: () => Promise<boolean>) {
    setBusy(true);
    try { if (await fn()) close(); } finally { setBusy(false); }
  }

  const title = view === "report" ? t("post.reportHeading") : view === "block" ? t("feed.menu.block", { name })
    : view === "delete" ? t("feed.menu.delete") : t("feed.menu.title");
  const back = <button type="button" className="btn btn-ghost" onClick={() => setView("list")} disabled={busy}>{t("feed.menu.back")}</button>;
  const footer = view === "block" ? <>{back}<button type="button" className="btn btn-danger" disabled={busy}
      onClick={() => void run(onBlock)}>{t("feed.menu.block", { name })}</button></>
    : view === "delete" ? <>{back}<button type="button" className="btn btn-danger" disabled={busy}
      onClick={() => void run(onDelete)}>{t("post.delete")}</button></>
    : undefined;

  return (
    <BottomSheet open={open} onClose={close} title={title} footer={footer} width={440}>
      {view === "list" && (
        <ul className="pmenu" role="list">
          {s.discuss_group_id
            ? <Item glyph="talk" href={`/chats/${encodeURIComponent(s.discuss_group_id)}`}>{t("feed.menu.discussion")}</Item>
            : <Item glyph="talk" onClick={() => { close(); onDiscuss(); }} hint={t("post.discussHint")}>{t("feed.menu.discuss")}</Item>}
          {!detail && <Item glyph="answer" href={threadHref}>{t("feed.menu.thread")}</Item>}
          {!s.mine && (reported
            ? <li className="pmenu-done"><Glyph k="done" />{t("feed.menu.reported")}</li>
            : <Item glyph="report" onClick={() => setView("report")} label={`${t("post.report")} ${t("post.reportHint", { name })}`}>
                {t("feed.menu.report")}</Item>)}
          {!s.mine && s.author && <Item glyph="stop" danger onClick={() => setView("block")}>{t("feed.menu.block", { name })}</Item>}
          {s.mine && <Item glyph="erase" danger onClick={() => setView("delete")}>{t("feed.menu.delete")}</Item>}
        </ul>
      )}
      {view === "report" && (
        <ReportPostForm statusId={s.id} className="stack pmenu-form" onDone={(m) => { close(); onReported(m); }} />
      )}
      {view === "block" && <p className="pmenu-ask">{t("feed.block.ask", { name })}</p>}
      {view === "delete" && <p className="pmenu-ask">{t("post.deleteAsk")} {t("feed.delete.final")}</p>}
    </BottomSheet>
  );
}

function Item({ glyph, children, href, onClick, danger = false, hint, label }: {
  glyph: GlyphName; children: ReactNode; href?: string; onClick?: () => void; danger?: boolean; hint?: string; label?: string;
}) {
  const cls = `pmenu-item press${danger ? " is-danger" : ""}`;
  const inner = <><Glyph k={glyph} /><span>{children}{hint && <span className="sr-only"> {hint}</span>}</span></>;
  return (
    <li>
      {href ? <Link className={cls} href={href}>{inner}</Link>
        : <button type="button" className={cls} onClick={onClick} aria-label={label}>{inner}</button>}
    </li>
  );
}
