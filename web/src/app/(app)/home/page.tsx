"use client";
import { BlindSpotCard } from "@/components/Wave2Cards";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { feed } from "@/lib/api";
import type { FeedStatus } from "@/lib/api/feed";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/ui";
import { EmptyState, IconButton, PullToRefresh, TabPanel, Tabs } from "@/components/kit";
import { FeedList } from "@/components/feed/FeedList";
import { HomeComposer } from "@/components/feed/HomeComposer";
import { Suggestions } from "@/components/feed/Suggestions";
import { useReloadPromise } from "@/components/feed/hooks";
import { usePagedFeed } from "@/lib/feed/paging";
import { FeedLinkEmpty } from "@/components/FeedLink";
import { useT } from "@/lib/i18n";
import { WhenEnabled } from "@/components/WhenEnabled";
import { readSeen } from "@/lib/feed/seen";
import { keep, restored } from "@/lib/feed/restore";
import "@/styles/home.css";

type Tab = "following" | "foryou" | "saved";
/** Posts per page (the API allows up to 40; smaller pages paint sooner and infinite scroll fetches the rest). */
const PAGE = 20;
/** The Following explainer shows on the first visit only (review N10). Only this flag is kept, on this device. */
const NOTE_KEY = "agora.home.followingNoteSeen";

/** True the first time this device opens Home (then never again). False while server rendering. */
function useFirstVisit(): boolean {
  const [first, setFirst] = useState(false);
  useEffect(() => {
    try {
      if (window.localStorage.getItem(NOTE_KEY)) return;
      window.localStorage.setItem(NOTE_KEY, "1");
      setFirst(true);  // eslint-disable-line react-hooks/set-state-in-effect -- read once from storage after hydration
    } catch { /* storage blocked: no explainer */ }
  }, []);
  return first;
}

export default function HomePage() {
  const t = useT();
  // Home opens on Following (newest first) unless the member chose For you in Settings > Home feed.
  const prefs = useApi(() => feed.preferences(), [], { key: ["feed", "preferences"], staleMs: 0 });
  const [picked, setTab] = useState<Tab | null>(() => restored<Tab>("home.tab") ?? null);
  useEffect(() => { if (picked) keep("home.tab", picked); }, [picked]);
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
  const timeline = usePagedFeed((c) => feed.homeTimeline(PAGE, c), [], { keepAs: "home.following" });
  const forYou = usePagedFeed((c) => feed.forYouTimeline(PAGE, c ? [] : readSeen(), c), [], { keepAs: "home.foryou" });
  // Saved posts page like Home (`max_id` = the previous `next_max_id`), read when the tab opens.
  const saved = usePagedFeed((c) => feed.bookmarks(PAGE, c), [], { enabled: tab === "saved" });
  const firstVisit = useFirstVisit();
  const current = tab === "following" ? timeline : tab === "foryou" ? forYou : saved;
  const refresh = useReloadPromise(current);
  // Posting needs a linked feed: no composer until it is connected (a post could only fail); the feed column's one
  // empty state is the connect step.
  const unlinked = timeline.data?.feed_linked === false;

  const note = current.data?.feed_linked === false ? null : tab === "saved" ? t("post.savedPrivate")
    : tab === "following" ? (firstVisit ? t("home.followingNote") : null)
    : forYou.data?.ranker === "personal" && forYou.data.feed_linked !== false ? (
      forYou.data.cold_start ? <>{t("fy.cold")} <Link href="/profile">{t("fy.coldLink")}</Link>{" "}<Link href="/settings/feed">{t("fy.settingsLink")}</Link></>
        : <>{forYou.data.personalized === false ? t("fy.off") : t("fy.note")}{" "}<Link href="/settings/feed">{t("fy.settingsLink")}</Link></>
    ) : null;

  const empty = tab === "following" ? (
    <EmptyState glyph="voice" title={t("feed.empty.following.title")} text={t("feed.empty.following.text")}
      actions={[{ label: t("feed.empty.discover"), href: "/discover" }, ...(unlinked ? [] : [{ label: t("feed.empty.write"), onClick: () => setComposing(true) }])]} />
  ) : tab === "foryou" ? (
    <EmptyState glyph="recommend" title={t("feed.empty.foryou.title")} text={t("feed.empty.foryou.text")}
      actions={[{ label: t("feed.empty.foryou.profile"), href: "/profile" }, { label: t("feed.empty.foryou.settings"), href: "/settings/feed" }]} />
  ) : (
    <EmptyState glyph="shelf" title={t("feed.empty.saved.title")} text={t("feed.empty.saved.text")}
      actions={[{ label: t("feed.empty.saved.browse"), onClick: () => pick("following") }, { label: t("feed.empty.discover"), href: "/discover" }]} />
  );

  return (
    <>
      <PageHeader title={t("home.title")} subtitle={t("home.subtitle")}
        actions={<IconButton icon="↻" label={t("feed.refresh")} className={`kit-narrow-hide feed-refresh${current.fetching && current.data ? " is-busy" : ""}`}
          onClick={() => void refresh()} disabled={current.fetching && !!current.data} />} />
      <div className="home-layout">
        <div className="home-main">
          {!unlinked && (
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
            {/* The note's line is always there (empty when there is no note), so the list never jumps when the
                first-visit note appears after load or is gone on the next visit (D5). The Following note is kept short
                enough for one line at 320px (en and fr), so it never takes a second line on phones. */}
            <p className={`feed-note${note ? "" : " is-empty"}`} aria-hidden={note ? undefined : true}>{note}</p>
            <PullToRefresh onRefresh={refresh} refreshingLabel={t("feed.refreshing")}>
              {current.data?.feed_linked === false
                ? <FeedLinkEmpty />
                : <FeedList key={tab} state={current} fresh={tab === "following" ? fresh : undefined} emptyState={empty}
                    trackSeen={tab === "foryou" && forYou.data?.ranker === "personal"}
                    onReplied={tab === "following" ? timeline.reload : undefined} onRefresh={() => void refresh()} />}
            </PullToRefresh>
          </TabPanel>
        </div>
        <aside className={`home-aside${current.data || current.error ? "" : " is-waiting"}`} aria-label={t("home.suggestions")}>
          <Suggestions />
          <WhenEnabled module="rosetta"><BlindSpotCard /></WhenEnabled>
        </aside>
      </div>
    </>
  );
}
