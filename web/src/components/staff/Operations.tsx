"use client";
// Staff: running the launch core. Tabs a moderator can do nothing on are left out; the server refuses them as well.
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { EmptyState, Skeleton, TabPanel, Tabs } from "@/components/kit";
import { AccessOps } from "./ops/AccessOps";
import { AccountsOps } from "./ops/AccountsOps";
import { AlarmOps } from "./ops/AlarmOps";
import { CrashOps } from "./ops/CrashOps";
import { DeliveryOps } from "./ops/DeliveryOps";
import { HealthOps } from "./ops/HealthOps";
import { LaunchOps } from "./ops/LaunchOps";
import { SafetyOps } from "./ops/SafetyOps";
import { useStaffRole } from "./staffKit";

const TABS = [
  { id: "health", label: "Health", admin: false }, { id: "accounts", label: "Accounts", admin: false }, { id: "delivery", label: "Delivery", admin: true }, { id: "safety", label: "Safety", admin: true },
  { id: "alarms", label: "Alarms", admin: true }, { id: "errors", label: "Page errors", admin: false }, { id: "access", label: "Staff access", admin: false },
  { id: "launch", label: "Launch", admin: false },
];

export function Operations() {
  const { ready, admin, staff } = useStaffRole();
  // /operations?tab=delivery opens that tab (other staff screens link to it).
  const [picked, setTab] = useState(useSearchParams()?.get("tab") ?? "accounts");
  if (!ready) return <Skeleton variant="card" count={2} label="Loading operations" />;
  if (!staff) return <EmptyState glyph="private" title="Staff only" text="Operations are handled by Agora staff." />;
  const tabs = TABS.filter((t) => admin || !t.admin);
  const tab = tabs.some((t) => t.id === picked) ? picked : "accounts";
  return (
    <>
      <Tabs base="ops" label="Operations" sticky items={tabs.map(({ id, label }) => ({ id, label }))} value={tab} onChange={setTab} />
      <TabPanel base="ops" id={tab}>
        {tab === "health" && <HealthOps />}
        {tab === "accounts" && <AccountsOps admin={admin} />}
        {tab === "delivery" && <DeliveryOps />}
        {tab === "safety" && <SafetyOps />}
        {tab === "alarms" && <AlarmOps />}
        {tab === "errors" && <CrashOps />}
        {tab === "launch" && <LaunchOps admin={admin} />}
        {tab === "access" && <AccessOps admin={admin} />}
      </TabPanel>
    </>
  );
}
