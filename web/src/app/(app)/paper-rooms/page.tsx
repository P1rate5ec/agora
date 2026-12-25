"use client";
import { Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { TabPanel, Tabs } from "@/components/kit";
import { ClubList } from "@/components/paperrooms/ClubList";
import { MyRooms, NetworkRooms } from "@/components/paperrooms/RoomList";

const TABS = [{ id: "rooms", label: "Rooms" }, { id: "network", label: "Network" }, { id: "clubs", label: "Clubs" }];

function PaperRooms() {
  const router = useRouter();
  const asked = useSearchParams().get("tab");
  const tab = TABS.find((t) => t.id === asked)?.id ?? "rooms";
  return (
    <>
      <PageHeader title="Paper Rooms" subtitle="Talk about a paper with the people you know." actions={<PreviewTag />} />
      <Tabs base="pr" label="Paper Rooms" items={TABS} value={tab} onChange={(id) => router.replace(id === "rooms" ? "/paper-rooms" : `/paper-rooms?tab=${id}`, { scroll: false })} sticky />
      <TabPanel base="pr" id={tab} className="pr-narrow">
        {tab === "rooms" ? <MyRooms /> : tab === "network" ? <NetworkRooms /> : <ClubList />}
      </TabPanel>
    </>
  );
}

export default function PaperRoomsPage() {
  return <Suspense><PaperRooms /></Suspense>;
}
