"use client";
/** Dev-only gallery of the UI kit (components/kit) inside the real app shell. Not linked anywhere; answers 404 in
 * production builds. Used for screenshots and by screen specialists to see each primitive in every theme. */
import { notFound } from "next/navigation";
import { useRef, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { PageHeader } from "@/components/ui";
import { Avatar, BottomSheet, EmptyState, ErrorState, Fab, IconButton, PullToRefresh, Skeleton, Tabs, TabPanel, pop, toast } from "@/components/kit";

export default function KitPreview() {
  if (process.env.NODE_ENV === "production") notFound();
  return <AppShell><Gallery /></AppShell>;
}

function Gallery() {
  const [tab, setTab] = useState("skeletons");
  const [sheet, setSheet] = useState(false);
  const [liked, setLiked] = useState(false);
  const likeRef = useRef<HTMLButtonElement>(null);
  return (
    <PullToRefresh onRefresh={() => new Promise((r) => setTimeout(r, 800))}>
      <PageHeader title="UI kit" subtitle="Every shared primitive, in the current theme." actions={
        <button type="button" className="btn btn-primary" onClick={() => setSheet(true)}>Open sheet</button>} />
      <Tabs base="kit" label="Kit sections" value={tab} onChange={setTab} sticky
        items={[{ id: "skeletons", label: "Skeletons" }, { id: "states", label: "States" }, { id: "controls", label: "Controls", count: 2 }]} />
      <TabPanel base="kit" id={tab}>
        {tab === "skeletons" && (
          <div className="stack">
            <Skeleton variant="post" count={2} />
            <Skeleton variant="row" count={3} />
            <Skeleton variant="field" count={2} />
          </div>
        )}
        {tab === "states" && (
          <div className="stack">
            <EmptyState glyph="voice" title="Your feed is quiet" text="Follow researchers to see their posts, or share your own."
              actions={[{ label: "Discover people", href: "/discover" }, { label: "Write a post", onClick: () => toast("Composer opens here") }]} />
            <ErrorState message="Could not load your notifications." onRetry={() => toast({ message: "Retrying", tone: "warning" })} />
          </div>
        )}
        {tab === "controls" && (
          <div className="stack">
            <div className="row">
              <Avatar name="Ada Okafor" size="xs" /><Avatar name="Ada Okafor" size="sm" /><Avatar name="Lin Haoran" size="md" ring />
              <Avatar name="Sofía Ramírez" size="lg" status="online" /><Avatar name="Agora" size="xl" ring />
            </div>
            <div className="row">
              <IconButton ref={likeRef} label={liked ? "Unlike, 38" : "Like, 37"} icon="star" count={liked ? 38 : 37} pressed={liked}
                onClick={() => { setLiked(!liked); pop(likeRef.current); }} />
              <IconButton label="Reply" icon="answer" variant="outline" />
              <IconButton label="Search" icon="search" variant="filled" />
            </div>
            <div className="row">
              <button type="button" className="btn" onClick={() => toast.undo("Post hidden from your feed", () => toast("Restored"))}>Toast with undo</button>
              <button type="button" className="btn btn-danger" onClick={() => toast({ message: "Could not send. Check your connection.", tone: "error" })}>Error toast</button>
            </div>
          </div>
        )}
      </TabPanel>
      <BottomSheet open={sheet} onClose={() => setSheet(false)} title="Connect with Lin Haoran" description="A short note helps them say yes."
        footer={<><button type="button" className="btn" onClick={() => setSheet(false)}>Cancel</button>
          <button type="button" className="btn btn-primary" onClick={() => { setSheet(false); toast.undo("Request sent", () => toast("Request withdrawn")); }}>Send request</button></>}>
        <div className="field">
          <label htmlFor="kit-note">Note</label>
          <textarea id="kit-note" defaultValue="Hi Lin, I saw you work on reaction-diffusion fronts…" />
        </div>
      </BottomSheet>
      <Fab label="Write a post" icon="write" onClick={() => toast("Composer opens here")} />
    </PullToRefresh>
  );
}
