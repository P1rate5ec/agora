"use client";
import { useState } from "react";
import { Skeleton, TabPanel, Tabs, toast } from "@/components/kit";
import { PageHeader } from "@/components/ui";
import { profile } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { assists, problem } from "./api";
import { Given, Received, usePages } from "./Lists";
import { WriteForm } from "./WriteForm";

type Tab = "write" | "received" | "given";

async function download() {
  try {
    const data = await assists.exportMine();
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = "my-thank-yous.json";
    a.click();
    URL.revokeObjectURL(url);
  } catch (x) {
    toast({ message: problem(x), tone: "error" });
  }
}

/** `to`: a member id to start a thank-you for (the link on their profile). `start`: the tab a notification names. */
export function AssistsScreen({ to, start = null }: { to: string | null; start?: Tab | null }) {
  const [tab, setTab] = useState<Tab | null>(start);
  const received = usePages(assists.received);
  const given = usePages(assists.given);
  const who = useApi(() => (to ? profile.get(to).catch(() => null) : Promise.resolve(null)), [to]);
  const waiting = received.state.data?.rows.filter((a) => a.status === "pending").length ?? 0;
  // Someone with a thank-you to answer lands on it; otherwise on the writing form. Decided once, when the list
  // arrives, so answering the last one does not move the screen.
  if (tab === null && (to || received.state.data || received.state.error)) setTab(!to && waiting > 0 ? "received" : "write");
  const current: Tab = tab ?? "write";
  return (
    <>
      <PageHeader title="Assists" subtitle="A signed thank-you for whoever got you unstuck. No points, no ranking." />
      <Tabs base="assists" label="Assists" value={current} onChange={(v) => setTab(v as Tab)} sticky
        items={[{ id: "write", label: "Write" }, { id: "received", label: "Received", count: waiting || undefined }, { id: "given", label: "Written" }]} />
      <TabPanel base="assists" id={current}>
        {tab === null ? <Skeleton variant="card" /> : current === "write" && (who.loading && to ? null : (
          <WriteForm key={who.data?.user_id ?? "none"} start={who.data ? { id: who.data.user_id, name: who.data.display_name } : null}
            onSent={() => { given.state.reload(); setTab("given"); }} />
        ))}
        {current === "received" && <Received pages={received} />}
        {current === "given" && <Given pages={given} />}
      </TabPanel>
      <p style={{ marginTop: 16 }}><button type="button" className="btn btn-sm btn-ghost" onClick={download}>Download my thank-yous</button></p>
    </>
  );
}
