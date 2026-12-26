"use client";
import Link from "next/link";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { Async, EmptyState, PageHeader, StatusTag } from "@/components/ui";
import { Notices, PreviewTag } from "@/components/FeatureScreen";
import { ifwevanish, type DepositSummary } from "@/lib/api/ifwevanish";
import { useApi } from "@/lib/useApi";
import { DepositPage } from "./DepositPage";
import { Problem, useAct } from "./parts";
import { Setup } from "./Setup";
import { ROLE, STATE, summaryLine } from "./words";

const HOME = "/if-we-vanish";
const link = (id: string) => `${HOME}?deposit=${encodeURIComponent(id)}`;

/** `depositId` comes from the address, so a notification can open one deposit directly. */
export function IfWeVanishScreen({ depositId }: { depositId: string | null }) {
  return depositId ? <DepositPage key={depositId} id={depositId} /> : <Home />;
}

function Home() {
  const router = useRouter();
  const [making, setMaking] = useState(false);
  const first = useApi(() => ifwevanish.list(), []);
  const [more, setMore] = useState<{ items: DepositSummary[]; next: number | null } | null>(null);
  const { busy, err, act } = useAct();
  const next = more ? more.next : first.data?.next_offset ?? null;
  const items = [...(first.data?.items ?? []), ...(more?.items ?? [])];

  async function load() {
    const page = await act(() => ifwevanish.list(next!));
    if (page) setMore({ items: [...(more?.items ?? []), ...page.items], next: page.next_offset });
  }
  return (
    <>
      <PageHeader title="If We Vanish" subtitle="Leave code, models or instructions for named people, in case your group stops answering."
        actions={!making && <><PreviewTag /><button type="button" className="btn btn-primary" onClick={() => setMaking(true)}>New deposit</button></>} />
      <Notices items={["Not legal advice."]} />
      {making ? <Setup onCancel={() => setMaking(false)} onDone={(d) => router.push(link(d.id))} /> : (
        <Async state={first} empty={(d) => d.items.length === 0} emptyState={
          <EmptyState k="bequeath" title="No deposits yet"
            text="Encrypt your material here and name who may receive it. As long as someone checks in, it stays closed. If everyone falls silent, the people you chose decide together whether it opens."
            actions={[{ label: "Make a deposit", onClick: () => setMaking(true) }]} />}>
          {() => (
            <div className="stack">
              <Rows label="Needs you" items={items.filter((d) => d.needs_you)} />
              <Rows label={items.some((d) => d.needs_you) ? "Other deposits" : "Deposits"} items={items.filter((d) => !d.needs_you)} />
              <Problem text={err} />
              {next !== null && <div><button type="button" className="btn" disabled={busy} onClick={() => void load()}>{busy ? "Loading…" : "Show more"}</button></div>}
            </div>
          )}
        </Async>
      )}
    </>
  );
}

function Rows({ label, items }: { label: string; items: DepositSummary[] }) {
  if (!items.length) return null;
  return (
    <section aria-label={label} className="stack">
      <h2>{label}</h2>
      <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }}>
        {items.map((d) => (
          <li key={d.id} className="card">
            <div className="spread">
              <h3 style={{ margin: 0, overflowWrap: "anywhere" }}><Link href={link(d.id)}>{d.title}</Link></h3>
              <StatusTag status={d.state} label={STATE[d.state]} />
            </div>
            <p className="small" style={{ margin: "4px 0 0" }}>{summaryLine(d)}</p>
            <p className="small muted" style={{ margin: 0 }}>{d.depositor_name} · {d.your_roles.map((r) => ROLE[r]).join(" · ")}</p>
            {d.health === "broken" && d.state === "active" && d.your_roles.includes("company") && <p className="small" style={{ margin: 0 }}>Needs care: as it stands, nothing could be released.</p>}
          </li>
        ))}
      </ul>
    </section>
  );
}
