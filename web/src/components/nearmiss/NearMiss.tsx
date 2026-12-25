"use client";
import { GroupTabs } from "@/components/raceradar/GroupTabs";
import { TestsTab } from "./TestsTab";
import { ShareTab } from "./ShareTab";
import { MineTab } from "./MineTab";
import { CirclesTab } from "./CirclesTab";

const TABS = [{ id: "tests", label: "Tests" }, { id: "share", label: "Share" }, { id: "mine", label: "Ours" }, { id: "circles", label: "Circles" }];

export function NearMiss() {
  return (
    <GroupTabs base="nm" label="Near-Miss Exchange" tabs={TABS}>
      {(group, tab, go) => tab === "tests" ? <TestsTab groupId={group.id} go={go} />
        : tab === "share" ? <ShareTab groupId={group.id} go={go} />
        : tab === "mine" ? <MineTab groupId={group.id} admin={group.my_role === "admin"} />
        : <CirclesTab groupId={group.id} admin={group.my_role === "admin"} />}
    </GroupTabs>
  );
}
