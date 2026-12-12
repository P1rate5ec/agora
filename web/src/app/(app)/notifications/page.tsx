"use client";
import { useState } from "react";
import { notifications } from "@/lib/api";
import type { Notification } from "@/lib/api/notifications";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/ui";
import Link from "next/link";
import { EmptyState, ErrorState, PullToRefresh, Skeleton, TabPanel, Tabs, toast, useInfiniteScroll } from "@/components/kit";
import { NotificationRow } from "@/components/notifications/NotificationRow";
import { byDay, matchesFilter, type NotifFilter } from "@/components/notifications/notifKinds";
import { useT } from "@/lib/i18n";
import "@/styles/chats.css";

const FILTERS: { id: NotifFilter; key: "notif.tab.all" | "notif.tab.mentions" | "notif.tab.requests" | "notif.tab.groups" }[] = [
  { id: "all", key: "notif.tab.all" }, { id: "mentions", key: "notif.tab.mentions" },
  { id: "requests", key: "notif.tab.requests" }, { id: "groups", key: "notif.tab.groups" },
];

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
  const items = list.data ?? [];

  /** Optimistic: the change shows at once and is rolled back with the reason if the server refuses (Kimi UI gate 6). */
  async function optimistic(next: Notification[], call: () => Promise<unknown>, done?: string) {
    const before = items;
    setErr(null);
    list.setData(next);
    try {
      await call();
      if (done) toast({ message: done, tone: "success" });
    } catch (e) {
      list.setData(before);
      setErr(e instanceof Error ? e.message : t("notif.failed"));
    }
  }
  const read = (n: Notification) => {
    if (n.read) return;
    void optimistic(items.map((x) => (x.id === n.id ? { ...x, read: true } : x)), () => notifications.markRead(n.id));
  };
  const readAll = () => void optimistic(items.map((x) => ({ ...x, read: true })), () => notifications.markAllRead(), t("notif.allRead"));
  async function older() {
    if (!next || loadingOlder) return;
    setLoadingOlder(true);
    setErr(null);
    try {
      const page = await notifications.page(next);
      setNext(page.next_before ?? null);
      list.setData([...items, ...page.items]);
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
  const { today, earlier } = byDay(shown);
  const group = (label: string, rows: Notification[]) => rows.length > 0 && (
    <section aria-label={label}>
      <h2 className="notif-day">{label}</h2>
      <ul className="notif-list">
        {rows.map((n) => <li key={n.id}><NotificationRow n={n} onOpen={read} onRead={read} /></li>)}
      </ul>
    </section>
  );

  return (
    <>
      <PageHeader title={t("notif.title")} subtitle={t("notif.subtitle")} />
      <Tabs base="notif" label={t("notif.title")} value={filter} onChange={(v) => setFilter(v as NotifFilter)} sticky
        items={FILTERS.map((f) => ({ id: f.id, label: t(f.key), count: list.data ? unread.filter((n) => matchesFilter(n, f.id)).length : undefined }))} />
      <div className="kit-tabs-after">
        <span className="kit-grow" />
        <button type="button" className="btn btn-sm btn-ghost" onClick={readAll} disabled={!list.data || unread.length === 0}>{t("notif.markAll")}</button>
        <Link className="btn btn-sm btn-ghost" href="/settings#notifications">{t("notif.settings")}</Link>
      </div>
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      {list.error ? <ErrorState message={t("notif.loadError", { error: list.error })} onRetry={list.reload} />
        : list.loading || !list.data ? <Skeleton variant="row" count={6} />
          : (
            <PullToRefresh onRefresh={refresh}>
              <TabPanel base="notif" id={filter}>
                {shown.length === 0 ? (
                  filter === "all"
                    ? <EmptyState glyph="done" title={t("common.empty.caughtUp")} text={t("notif.empty.text")}
                        actions={[{ label: t("notif.settings"), href: "/settings#notifications" }]} />
                    : <EmptyState compact glyph="empty" text={t("notif.empty.filtered")} actions={[{ label: t("notif.tab.all"), onClick: () => setFilter("all") }]} />
                ) : (<>
                  {group(t("notif.today"), today)}
                  {group(t("notif.earlier"), earlier)}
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
