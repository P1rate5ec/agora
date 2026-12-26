"use client";
import { useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { notifications } from "@/lib/api";
import { notificationLink, type Notification } from "@/lib/api/notifications";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/ui";
import { ActionItem, ActionSheet, EmptyState, ErrorState, IconButton, PullToRefresh, Skeleton, TabPanel, Tabs, toast, useInfiniteScroll } from "@/components/kit";
import { MoreIcon } from "@/components/ChatList";
import { NotificationRow } from "@/components/notifications/NotificationRow";
import { byDay, matchesFilter, type NotifFilter } from "@/components/notifications/notifKinds";
import { useT } from "@/lib/i18n";
import "@/styles/chats.css";

const FILTERS: { id: NotifFilter; key: "notif.tab.all" | "notif.tab.mentions" | "notif.tab.requests" | "notif.tab.groups" }[] = [
  { id: "all", key: "notif.tab.all" }, { id: "mentions", key: "notif.tab.mentions" },
  { id: "requests", key: "notif.tab.requests" }, { id: "groups", key: "notif.tab.groups" },
];
/** M32: each filter says what would show up there. */
const EMPTY = {
  mentions: { glyph: "ear", title: "notif.empty.mentions.title", text: "notif.empty.mentions.text" },
  requests: { glyph: "bond", title: "notif.empty.requests.title", text: "notif.empty.requests.text" },
  groups: { glyph: "group", title: "notif.empty.groups.title", text: "notif.empty.groups.text" },
} as const;

export default function NotificationsPage() {
  const t = useT();
  const [next, setNext] = useState<string | null>(null);
  const [filter, setFilter] = useState<NotifFilter>("all");
  const [loadingOlder, setLoadingOlder] = useState(false);
  const list = useApi(async () => {
    const page = await notifications.page();
    setNext(page.next_before ?? null);
    return page.items;
  });
  const [err, setErr] = useState<string | null>(null);
  // From a push: straight on to what it is about. The API says where that is, for this member, now.
  const router = useRouter();
  const opened = useSearchParams()?.get("open") ?? null;
  useEffect(() => {
    if (opened) notifications.markRead(opened).then((n) => router.replace(notificationLink(n) ?? "/notifications"), () => router.replace("/notifications"));
  }, [opened, router]);
  const [more, setMore] = useState(false);
  const items = list.data ?? [];

  /** Optimistic: the change shows at once and is rolled back with the reason if the server refuses (Kimi UI gate 6). */
  // `change` runs on the latest list (not the one this render saw), and a refusal undoes only that change.
  async function optimistic(change: (n: Notification) => Notification, ids: Set<string> | null, call: () => Promise<unknown>, done?: string) {
    const before = new Map(items.filter((x) => !ids || ids.has(x.id)).map((x) => [x.id, x]));
    setErr(null);
    list.setData((cur) => (cur ?? []).map((x) => (!ids || ids.has(x.id) ? change(x) : x)));
    try {
      await call();
      if (done) toast({ message: done, tone: "success" });
    } catch (e) {
      list.setData((cur) => (cur ?? []).map((x) => before.get(x.id) ?? x));
      setErr(e instanceof Error ? e.message : t("notif.failed"));
    }
  }
  const read = (n: Notification) => {
    if (n.read) return;
    void optimistic((x) => ({ ...x, read: true }), new Set([n.id]), () => notifications.markRead(n.id));
  };
  const readAll = () => void optimistic((x) => ({ ...x, read: true }), null, () => notifications.markAllRead(), t("notif.allRead"));
  async function older() {
    if (!next || loadingOlder) return;
    setLoadingOlder(true);
    setErr(null);
    try {
      const page = await notifications.page(next);
      setNext(page.next_before ?? null);
      list.setData((cur) => { const have = new Set((cur ?? []).map((x) => x.id)); return [...(cur ?? []), ...page.items.filter((x) => !have.has(x.id))]; });
    } catch (e) {
      setErr(e instanceof Error ? e.message : t("notif.failed"));
    } finally {
      setLoadingOlder(false);
    }
  }
  const sentinel = useInfiniteScroll({ onLoadMore: () => void older(), hasMore: Boolean(next), loading: loadingOlder });
  const refresh = async () => {
    try {
      const page = await notifications.page();
      setNext(page.next_before ?? null);
      list.setData(page.items);
    } catch (e) {
      toast({ message: e instanceof Error ? e.message : t("notif.failed"), tone: "error" });
    }
  };

  const unread = items.filter((n) => !n.read);
  const shown = items.filter((n) => matchesFilter(n, filter));
  const unreadHere = shown.filter((n) => !n.read).length;
  const { today, week, earlier } = byDay(shown);
  const group = (id: string, label: string, rows: Notification[]) => rows.length > 0 && (
    <section aria-labelledby={id}>
      <h2 id={id} className="notif-day">{label}</h2>
      <ul className="notif-list">
        {rows.map((n) => <li key={n.id}><NotificationRow n={n} onOpen={read} onRead={read} /></li>)}
      </ul>
    </section>
  );
  const close = () => setMore(false);

  return (
    <>
      <PageHeader title={t("notif.title")} subtitle={t("notif.subtitle")} />
      <Tabs base="notif" label={t("notif.title")} value={filter} onChange={(v) => setFilter(v as NotifFilter)} sticky
        items={FILTERS.map((f) => ({ id: f.id, label: t(f.key), count: list.data ? unread.filter((n) => matchesFilter(n, f.id)).length : undefined }))} />
      {/* S6: the same meta line as Chats: status left, "Mark all read" right, the rest in the overflow sheet. */}
      <div className="inbox-meta notif-meta-line">
        <span className="inbox-meta-note" aria-live="polite">{list.data && unreadHere > 0 ? t("notif.unreadCount", { count: unreadHere }) : ""}</span>
        <span className="inbox-meta-acts">
          <button type="button" className="btn btn-sm btn-ghost inbox-meta-act" onClick={readAll} disabled={!list.data || unread.length === 0}>{t("notif.markAll")}</button>
          <IconButton label={t("notif.more")} icon={MoreIcon} aria-haspopup="dialog" onClick={() => setMore(true)} />
        </span>
      </div>
      <ActionSheet open={more} onClose={close} title={t("notif.title")}>
        <ActionItem glyph="bell" href="/settings/notifications">{t("notif.settings")}</ActionItem>
        <ActionItem glyph="again" onClick={() => { close(); void list.reload(); }}>{t("notif.refresh")}</ActionItem>
      </ActionSheet>
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      {list.error ? <ErrorState message={t("notif.loadError", { error: list.error })} onRetry={list.reload} />
        : list.loading || !list.data ? <Skeleton variant="row" count={6} />
          : (
            <PullToRefresh onRefresh={refresh}>
              <TabPanel base="notif" id={filter}>
                {shown.length === 0 ? (
                  filter === "all"
                    ? <EmptyState glyph="done" title={t("common.empty.caughtUp")} text={t("notif.empty.text")}
                        actions={[{ label: t("notif.settings"), href: "/settings/notifications" }]} />
                    : <EmptyState glyph={EMPTY[filter].glyph} title={t(EMPTY[filter].title)} text={t(EMPTY[filter].text)}
                        actions={[{ label: t("notif.seeAll"), onClick: () => setFilter("all") }]} />
                ) : (<>
                  {group("notif-today", t("notif.today"), today)}
                  {group("notif-week", t("notif.thisWeek"), week)}
                  {group("notif-earlier", t("notif.earlier"), earlier)}
                </>)}
                {next && (
                  <div className="notif-more" ref={sentinel}>
                    <button type="button" className="btn btn-sm" onClick={() => void older()} disabled={loadingOlder}>{t("notif.older")}</button>
                  </div>
                )}
              </TabPanel>
            </PullToRefresh>
          )}
    </>
  );
}
