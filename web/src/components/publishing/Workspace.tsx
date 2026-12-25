"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect } from "react";
import { publishing, type Manuscript } from "@/lib/api/publishing";
import { TabPanel, Tabs } from "@/components/kit";
import { AuthorsPanel } from "./AuthorsPanel";
import { ChecksPanel } from "./ChecksPanel";
import { DetailsPanel } from "./DetailsPanel";
import { JournalPanel } from "./JournalPanel";
import { NowCard } from "./NowCard";
import { ReviewsPanel } from "./ReviewsPanel";
import { TextPanel } from "./TextPanel";
import { Doi, StageBar } from "./parts";
import { stageOf, STATUS } from "./words";

export interface PanelProps {
  m: Manuscript;
  /** Show the state the server returned, or load it again. */
  onChange: (m?: Manuscript) => void;
  go: (tab: string) => void;
}
const TABS = ["text", "authors", "reviews", "checks", "journal", "details"];

/** One manuscript: where it stands and what comes next, then its text, authors, reviews, checks and details. */
export function Workspace({ m, onChange }: { m: Manuscript; onChange: (m?: Manuscript) => void }) {
  const router = useRouter();
  const asked = useSearchParams()?.get("tab") ?? "";
  const journal = m.journals_enabled && ["reviewed", "accepted", "published"].includes(m.status);
  const tab = TABS.includes(asked) && (asked !== "journal" || journal) ? asked : "text";
  const go = (t: string) => router.replace(`/publishing/${encodeURIComponent(m.id)}${t === "text" ? "" : `?tab=${t}`}`, { scroll: false });
  const sending = m.deposits.some((d) => d.status === "sending");
  useEffect(() => {  // the archive answers after the request: look again while something is on its way
    if (!sending) return;
    const t = setInterval(() => { publishing.get(m.id).then((x) => onChange(x), () => undefined); }, 5000);
    return () => clearInterval(t);
  }, [sending, m.id, onChange]);
  const panel = { m, onChange, go };
  return (
    <div className="stack">
      <p className="muted" style={{ margin: 0 }}>{m.group_name || "Another group"} · {STATUS[m.status]}{m.round > 1 ? ` · round ${m.round}` : ""}{m.doi && <> · <Doi doi={m.doi} isTest={m.is_test} /></>}</p>
      {m.status !== "withdrawn" && <StageBar at={stageOf(m)} />}
      <NowCard {...panel} />
      <Tabs base="ms" label="Manuscript" value={tab} onChange={go} items={[{ id: "text", label: "Text" }, { id: "authors", label: "Authors" }, { id: "reviews", label: "Reviews" }, { id: "checks", label: "Checks" },
        ...(journal ? [{ id: "journal", label: "Journal" }] : []), { id: "details", label: "Details" }]} />
      <TabPanel base="ms" id={tab}>
        {tab === "text" && <TextPanel {...panel} />}
        {tab === "authors" && <AuthorsPanel {...panel} />}
        {tab === "reviews" && <ReviewsPanel {...panel} />}
        {tab === "checks" && <ChecksPanel {...panel} />}
        {tab === "journal" && <JournalPanel {...panel} />}
        {tab === "details" && <DetailsPanel {...panel} key={m.versions.length + m.status} />}
      </TabPanel>
      <p className="notice" role="note">{m.statement}</p>
    </div>
  );
}
