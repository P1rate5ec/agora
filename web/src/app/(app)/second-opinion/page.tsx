"use client";
import { Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import type { Escalation } from "@/lib/api/secondopinion";
import { secondopinion } from "@/lib/api/secondopinion";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { BottomSheet, Skeleton, Tabs, TabPanel } from "@/components/kit";
import { AskForm, Sent } from "@/components/secondopinion/AskForm";
import { MyQuestions, ToHelp } from "@/components/secondopinion/Lists";
import { ExpertProfile } from "@/components/secondopinion/ExpertProfile";

const TABS = ["mine", "help", "expert"] as const;

export default function SecondOpinionPage() {
  return <Suspense fallback={<Skeleton variant="row" count={3} />}><Screen /></Suspense>;
}

function Screen() {
  const router = useRouter();
  const asked = useSearchParams().get("tab");
  const tab = TABS.find((t) => t === asked) ?? "mine";
  const go = (t: string) => router.replace(`/second-opinion?tab=${t}`, { scroll: false });
  const [asking, setAsking] = useState(false);
  const [sent, setSent] = useState<Escalation | null>(null);
  const [version, setVersion] = useState(0);
  const inbox = useApi(() => secondopinion.inbox(), []);
  const waiting = inbox.data?.filter((r) => r.actions.includes("claim") || r.actions.includes("answer")).length ?? 0;
  const ask = () => { setSent(null); setAsking(true); };
  return (
    <>
      <PageHeader title="Second Opinion" subtitle="Stuck? A teammate or a verified expert answers. Free."
        actions={<div className="row"><PreviewTag /><button type="button" className="btn btn-primary" onClick={ask}>Ask a question</button></div>} />
      <Tabs base="so" label="Second Opinion" sticky value={tab} onChange={go}
        items={[{ id: "mine", label: "My questions" }, { id: "help", label: "To help", count: waiting || undefined }, { id: "expert", label: "Expert" }]} />
      <TabPanel base="so" id={tab}>
        {tab === "mine" && <MyQuestions key={version} onAsk={ask} />}
        {tab === "help" && <ToHelp onProfile={() => go("expert")} />}
        {tab === "expert" && <ExpertProfile />}
      </TabPanel>
      <BottomSheet open={asking} onClose={() => setAsking(false)} title="Ask a question">
        {sent ? <Sent esc={sent} /> : (
          <AskForm context={{ contextKind: "other" }} onSent={(e) => { setSent(e); setVersion((v) => v + 1); }} onCancel={() => setAsking(false)} />
        )}
      </BottomSheet>
    </>
  );
}
