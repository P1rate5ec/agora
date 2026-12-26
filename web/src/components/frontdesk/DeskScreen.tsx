"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ApiError } from "@/lib/api/http";
import { frontdesk, type Desk } from "@/lib/api/frontdesk";
import { useApi } from "@/lib/useApi";
import { useAction } from "@/lib/useAction";
import { EmptyState, ErrorState, Skeleton, TabPanel, Tabs, toast } from "@/components/kit";
import { PageHeader } from "@/components/ui";
import { Notes } from "./Notes";
import { Numbers } from "./Numbers";
import { Queue } from "./Queue";
import { Settings } from "./Settings";
import { paperLine } from "./words";

const VIEWS = ["questions", "notes", "settings", "numbers"] as const;
type View = (typeof VIEWS)[number];

/** One desk as its owner or a helper runs it. */
export function DeskScreen({ id }: { id: string }) {
  const params = useSearchParams();
  const router = useRouter();
  const state = useApi(() => frontdesk.get(id).catch((x) => {
    if (x instanceof ApiError && (x.status === 404 || x.status === 403)) return null;
    throw x;
  }), [id]);
  const view: View = VIEWS.find((v) => v === params.get("view")) ?? "questions";
  const back = { label: "Front Desk", href: "/front-desk" };
  const d = state.data;
  if (state.error || d === undefined || d === null) {
    return (
      <>
        <PageHeader title="Desk" back={back} />
        {state.error ? <ErrorState message={state.error} onRetry={state.reload} />
          : d === null ? <EmptyState glyph="receive" title="This desk is not here" text="It may have been closed, or you no longer help on it." actions={[{ label: "My desks", href: "/front-desk" }]} />
          : <Skeleton variant="card" count={2} label="Loading the desk" />}
      </>
    );
  }
  const go = (v: string) => router.replace(`/front-desk?desk=${encodeURIComponent(id)}&view=${v}`);
  return (
    <>
      <PageHeader title={d.title} subtitle={paperLine(d)} topBarTitle="Desk" showTitleOnPhone back={back} />
      <div className="stack">
        <DeskState desk={d} onChange={state.setData} />
        <Tabs base="desk" label="This desk" value={view} onChange={go}
          items={[{ id: "questions", label: "Questions", count: d.waiting }, { id: "notes", label: "Notes" }, { id: "settings", label: "Settings" }, { id: "numbers", label: "Numbers" }]} />
        <TabPanel base="desk" id={view}>
          {view === "questions" && <Queue desk={d} focus={params.get("q")} onChange={state.reload} />}
          {view === "notes" && <Notes desk={d} />}
          {view === "settings" && <Settings desk={d} onChange={state.setData} />}
          {view === "numbers" && <Numbers desk={d} />}
        </TabPanel>
      </div>
    </>
  );
}

/** Is the page open, and if not, what to do about it. */
function DeskState({ desk, onChange }: { desk: Desk; onChange: (d: Desk) => void }) {
  const act = useAction();
  const path = `/desk/${encodeURIComponent(desk.slug)}`;
  if (desk.status === "active") {
    return (
      <div className="row">
        <Link href={path} className="btn btn-sm">See the public page</Link>
        <button type="button" className="btn btn-sm btn-ghost" onClick={async () => {
          try {
            await navigator.clipboard.writeText(`${window.location.origin}${path}`);
            toast("Link copied.");
          } catch {
            toast({ message: "Could not copy. Open the page and copy its address.", tone: "error" });
          }
        }}>Copy link</button>
        {desk.away && <span className="tag">You are away: questions wait quietly</span>}
      </div>
    );
  }
  if (desk.status === "taken_down") {
    return <p className="notice">Agora&apos;s moderators took this page down. Your notes are still here. <Link href="/help">Contact support</Link> if you think this is a mistake.</p>;
  }
  if (desk.status === "superseded") {
    return <p className="notice">An author of this paper confirmed their ORCID iD and opened its desk, so this one is no longer public. Your notes are only yours.</p>;
  }
  return (
    <section className="card stack" aria-label="Prove you are an author">
      <p><strong>The page is not public yet.</strong> We could not see that you wrote this paper.</p>
      <p className="small muted">The proof is your ORCID iD: sign in to Agora with ORCID, make sure the paper is on your ORCID record, then check again. If you cannot, a moderator will look at it. You can write notes in the meantime.</p>
      {act.error && <p role="alert" className="alert alert-error small">{act.error}</p>}
      <div className="row">
        <button type="button" className="btn btn-sm btn-primary" disabled={act.busy} onClick={async () => {
          const d = await act.run(() => frontdesk.create(desk.doi || desk.arxiv_id || desk.url || desk.title));
          if (!d) return;
          onChange(d);
          toast(d.status === "active" ? "Confirmed. Your desk is open." : "Still no match. Is the paper on your ORCID record?");
        }}>{act.busy ? "Checking…" : "Check again"}</button>
        <Link href={`/front-desk?desk=${encodeURIComponent(desk.id)}&view=notes`} className="btn btn-sm">Write notes</Link>
      </div>
    </section>
  );
}
