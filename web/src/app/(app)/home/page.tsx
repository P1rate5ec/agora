"use client";
import { BlindSpotCard } from "@/components/Wave2Cards";
import Link from "next/link";
import { useRef, useState } from "react";
import { feed } from "@/lib/api";
import type { FeedStatus } from "@/lib/api/feed";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/ui";
import { EmptyState, IconButton, PullToRefresh, TabPanel, Tabs } from "@/components/kit";
import { FeedList, OfflineNote } from "@/components/feed/FeedList";
import { HomeComposer } from "@/components/feed/HomeComposer";
import { Suggestions } from "@/components/feed/Suggestions";
import { useReloadPromise } from "@/components/feed/hooks";
import { FeedLinkCard } from "@/components/FeedLink";
import { useT } from "@/lib/i18n";
import { WhenEnabled } from "@/components/WhenEnabled";
import { readSeen } from "@/lib/feed/seen";
import "@/styles/home.css";

type Tab = "following" | "foryou" | "saved";

export default function HomePage() {
  const t = useT();
  // Home opens on Following (newest first) unless the member chose For you in Settings > Home feed.
  const prefs = useApi(() => feed.preferences());
  const [picked, setTab] = useState<Tab | null>(null);
  const tab: Tab = picked ?? (prefs.data?.home_default === "for_you" ? "foryou" : "following");
  // Your own new posts, shown at once: the feed engine adds a post to timelines in a background job, so the reload
  // right after posting can come back without it (seen on the test server under load).
  const [fresh, setFresh] = useState<FeedStatus[]>([]);
  const [composing, setComposing] = useState(false);
  // Switching tabs from further down the page starts the new list at its top, right under the tabs.
  const anchor = useRef<HTMLDivElement>(null);
  const pick = (v: Tab) => {
    setTab(v);
    if ((anchor.current?.getBoundingClientRect().top ?? 0) < 0) anchor.current?.scrollIntoView?.({ block: "start" });
  };
  const timeline = useApi(() => feed.homeTimeline());
  const forYou = useApi(() => feed.forYouTimeline(40, readSeen()));
  const saved = useApi(() => (tab === "saved" ? feed.bookmarks() : Promise.resolve({ items: [], feed_linked: true })), [tab]);
  const current = tab === "following" ? timeline : tab === "foryou" ? forYou : saved;
  const refresh = useReloadPromise(current);
  // Posting needs a linked feed: show the one-click connect where the composer would be, instead of letting the
  // member write a post that can only fail.
  const unlinked = timeline.data?.feed_linked === false;

  const note = tab === "saved" ? t("post.savedPrivate")
    : tab === "following" ? t("home.followingNote")
    : forYou.data?.ranker === "personal" && forYou.data.feed_linked !== false ? (
      forYou.data.cold_start ? <>{t("fy.cold")} <Link href="/profile">{t("fy.coldLink")}</Link>{" "}<Link href="/settings#feed">{t("fy.settingsLink")}</Link></>
        : <>{forYou.data.personalized === false ? t("fy.off") : t("fy.note")}{" "}<Link href="/settings#feed">{t("fy.settingsLink")}</Link></>
    ) : null;

  const empty = tab === "following" ? (
    <EmptyState glyph="voice" title={t("feed.empty.following.title")} text={t("feed.empty.following.text")}
      actions={[{ label: t("feed.empty.discover"), href: "/discover" }, ...(unlinked ? [] : [{ label: t("feed.empty.write"), onClick: () => setComposing(true) }])]} />
  ) : tab === "foryou" ? (
    <EmptyState glyph="recommend" title={t("feed.empty.foryou.title")} text={t("feed.empty.foryou.text")}
      actions={[{ label: t("feed.empty.foryou.profile"), href: "/profile" }, { label: t("feed.empty.foryou.settings"), href: "/settings#feed" }]} />
  ) : (
    <EmptyState glyph="shelf" title={t("feed.empty.saved.title")} text={t("feed.empty.saved.text")}
      actions={[{ label: t("feed.empty.saved.browse"), onClick: () => pick("following") }, { label: t("feed.empty.discover"), href: "/discover" }]} />
  );

  return (
    <>
      <PageHeader title={t("home.title")} subtitle={t("home.subtitle")} />
      <OfflineNote />
      <div className="home-layout">
        <div className="home-main">
          {unlinked ? <FeedLinkCard unavailable /> : (
            <HomeComposer open={composing} onOpenChange={setComposing} onPosted={(_id, st) => {
              if (st) setFresh((f) => [st, ...f.filter((x) => x.id !== st.id)]);
              timeline.reload();
              setTab("following");
            }} />
          )}
          <div ref={anchor} className="home-anchor" aria-hidden="true" />
          <Tabs base="feed" label={t("home.feedTabs")} sticky value={tab} onChange={(v) => pick(v as Tab)} className="home-tabs"
            items={[{ id: "following", label: t("home.following") }, { id: "foryou", label: t("home.forYou") }, { id: "saved", label: t("post.savedTab") }]} />
          <TabPanel base="feed" id={tab} className="home-panel">
            <div className="feed-note">
              <p className="feed-note-text">{note}</p>
              <IconButton icon={<span>↻</span>} label={t("feed.refresh")} className={`feed-refresh${current.fetching && current.data ? " is-busy" : ""}`}
                onClick={() => void refresh()} disabled={current.fetching && !!current.data} />
            </div>
            <PullToRefresh onRefresh={refresh} refreshingLabel={t("feed.refreshing")}>
              {current.data?.feed_linked === false
                ? <EmptyState glyph="voice" title={t("feed.notLinked.title")} text={t("home.notLinked")} />
                : <FeedList key={tab} state={current} fresh={tab === "following" ? fresh : undefined} emptyState={empty}
                    trackSeen={tab === "foryou" && forYou.data?.ranker === "personal"}
                    onReplied={tab === "following" ? timeline.reload : undefined} />}
            </PullToRefresh>
          </TabPanel>
        </div>
        <aside className="home-aside" aria-label={t("home.suggestions")}>
          <Suggestions />
          <WhenEnabled module="rosetta"><BlindSpotCard /></WhenEnabled>
        </aside>
      </div>
    </>
  );
}
