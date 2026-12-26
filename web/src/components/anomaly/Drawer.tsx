"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { anomaly, type AnomalyEntry, type AnomalyMatch } from "@/lib/api/anomaly";
import { groups } from "@/lib/api";
import { useQuery } from "@/lib/useApi";
import { Async, EmptyState, PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { StateTag, TabPanel, Tabs } from "@/components/kit";
import "@/styles/anomaly.css";
import { COMPARING, day, directionLabel, entryTitle, matchStatus, needsMe } from "./words";

export const entriesKey = ["anomaly", "entries"];
export const matchesKey = ["anomaly", "matches"];
const NEW = "/anomaly-drawer/new";

function EntryRow({ e, group }: { e: AnomalyEntry; group?: string }) {
  return (
    <li>
      <Link href={`/anomaly-drawer/${encodeURIComponent(e.id)}`} className="an-row">
        <span className="an-row-main">
          <strong>{entryTitle(e)}</strong>
          <span className="small muted">{e.mode === "hash_only" ? "Words kept on your device" : `${e.quantity ?? ""}: ${directionLabel(e.direction)}`}</span>
        </span>
        <span className="an-row-side small muted">
          {e.mine && e.comparing && <span className={`tag${e.comparing === "outdated" ? " tag-accent" : ""}`}>{COMPARING[e.comparing]}</span>}
          {!e.mine && e.author_name && <span>{e.author_name}</span>}
          {group && <span>{group}</span>}
          <span>{day(e.created_at)}</span>
        </span>
      </Link>
    </li>
  );
}

function Entries() {
  const state = useQuery(entriesKey, () => anomaly.entries());
  const mine = useQuery(["groups", "mine"], () => groups.mine());
  const groupName = (id: string | null) => (id ? mine.data?.find((g) => g.id === id)?.name : undefined);
  return (
    <Async state={state} skeleton="row" skeletonCount={3} empty={(d) => d.length === 0}
      emptyState={<EmptyState k="unusual" title="Your drawer is empty" text="Had a result that made no sense? Log it here. Only you can see it."
        actions={[{ label: "Log a result", href: NEW }]} />}>
      {(all) => {
        const own = all.filter((e) => e.mine);
        const shared = all.filter((e) => !e.mine);
        return (
          <div className="stack an-lists">
            {own.length > 0 && <ul className="plain an-list" aria-label="My results">{own.map((e) => <EntryRow key={e.id} e={e} group={groupName(e.group_id)} />)}</ul>}
            {shared.length > 0 && (
              <section aria-labelledby="an-shared">
                <h2 id="an-shared" className="an-h">From my groups</h2>
                <ul className="plain an-list">{shared.map((e) => <EntryRow key={e.id} e={e} group={groupName(e.group_id)} />)}</ul>
              </section>
            )}
          </div>
        );
      }}
    </Async>
  );
}

function MatchRow({ m }: { m: AnomalyMatch }) {
  return (
    <li>
      <Link href={`/anomaly-drawer/matches/${encodeURIComponent(m.match_id)}`} className="an-row">
        <span className="an-row-main">
          <strong>{m.person?.display_name || "Someone logged a similar result"}</strong>
          <span className="small muted">Your entry: {m.my_entry_label ?? "deleted"}</span>
        </span>
        <span className="an-row-side small muted">
          <StateTag tone={needsMe(m) ? "turn" : "quiet"}>{matchStatus(m)}</StateTag>
          <span>{day(m.created_on)}</span>
        </span>
      </Link>
    </li>
  );
}

export function Drawer({ tab }: { tab: "drawer" | "matches" }) {
  const router = useRouter();
  const matches = useQuery(matchesKey, () => anomaly.matches());
  const waiting = matches.data?.filter(needsMe).length ?? 0;
  return (
    <>
      <PageHeader title="Anomaly Drawer" showSubtitleOnPhone subtitle="Keep the results you cannot explain. If someone else logs the same one, you can both choose to be introduced."
        actions={<><PreviewTag /><Link href={NEW} className="btn btn-primary">Log a result</Link></>} />
      <Tabs base="an" label="Anomaly Drawer" value={tab} onChange={(t) => router.replace(t === "matches" ? "/anomaly-drawer?tab=matches" : "/anomaly-drawer", { scroll: false })}
        items={[{ id: "drawer", label: "My drawer" }, { id: "matches", label: "Matches", count: waiting }]} />
      <TabPanel base="an" id={tab}>
        {tab === "drawer" ? <Entries /> : (
          <Async state={matches} skeleton="row" empty={(d) => d.length === 0}
            emptyState={<EmptyState k="seek" title="No matches yet" text="Most odd results stay unmatched for a long time. We tell you here, and in your notifications, if someone logs a similar one." />}>
            {(list) => <ul className="plain an-list" aria-label="Matches">{list.map((m) => <MatchRow key={m.match_id} m={m} />)}</ul>}
          </Async>
        )}
      </TabPanel>
    </>
  );
}
