"use client";
import Link from "next/link";
import { useState } from "react";
import { PreviewTag } from "@/components/FeatureScreen";
import { ConfirmButton } from "@/components/Confirm";
import { Async, EmptyState, PageHeader, StatusTag } from "@/components/ui";
import { formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { CoopView } from "./CoopView";
import { FoundForm } from "./FoundForm";
import { Invitations } from "./Invitations";
import { coops, type FormerShare, type MyApplication, type MyCoop } from "./client";
import { LIST, Part, Problem, useAction } from "./parts";
import { money, percent } from "./words";

const OFF = "feature not enabled";
export const coopHref = (id: string) => `/co-op-model?coop=${encodeURIComponent(id)}`;

/** Co-op Model: `coopId` comes from the address (`?coop=`), so a co-op can be linked to and Back works;
 * `tab` (`&tab=`) is the part an alert points at. */
export function CoopModel({ coopId, tab = null, onOpen }: { coopId: string | null; tab?: string | null; onOpen: (id: string) => void }) {
  return coopId ? <CoopView key={`${coopId} ${tab}`} coopId={coopId} start={tab} /> : <Home onOpen={onOpen} />;
}

function Home({ onOpen }: { onOpen: (id: string) => void }) {
  const mine = useApi(() => coops.mine(), []);
  const [founding, setFounding] = useState(false);
  const [applied, setApplied] = useState(0);
  const off = mine.error === OFF;
  return (
    <div className="stack">
      <PageHeader title="Co-op Model" subtitle="Several groups train one model together, under rules they all agreed to." actions={<PreviewTag />} />
      {off ? <p className="notice" role="status">Co-op Model is not switched on here yet.</p> : (
        <>
          <Invitations onApplied={() => setApplied((n) => n + 1)} />
          {founding
            ? <FoundForm onCancel={() => setFounding(false)} onFounded={(c) => onOpen(c.id)} />
            : (
              <Part title="My co-ops" actions={<button type="button" className="btn btn-primary" onClick={() => setFounding(true)}>Start a co-op</button>}>
                <Async state={mine} empty={(d) => !d.length} emptyState={<EmptyState title="No co-op yet"
                  text="Start one with a group you run, then invite people from other groups. Each group keeps its own data; only a description and a fingerprint of each file are recorded." />}>
                  {(rows) => <ul className="stack" style={LIST}>{rows.map((c) => <CoopRow key={c.id} c={c} />)}</ul>}
                </Async>
              </Part>
            )}
          <Applications key={applied} />
          <Former />
        </>
      )}
    </div>
  );
}

function CoopRow({ c }: { c: MyCoop }) {
  const n = c.members.length;
  return (
    <li className="card stack">
      <div className="spread">
        <h3 style={{ overflowWrap: "anywhere" }}>{c.can_open ? <Link href={coopHref(c.id)}>{c.name}</Link> : c.name}</h3>
        <StatusTag status={c.status === "active" ? "open" : "closed"} label={c.status === "active" ? "Running" : "Closed"} />
      </div>
      {c.purpose && <p className="muted" style={{ overflowWrap: "anywhere" }}>{c.purpose}</p>}
      <p className="small muted">{n} {n === 1 ? "group" : "groups"}{c.base_model ? ` · starts from ${c.base_model}` : ""}</p>
      {!c.can_open && <p className="small muted">Your group is a member. Its representative and admins can open the co-op.</p>}
    </li>
  );
}

function Applications() {
  const state = useApi(() => coops.myApplications(), []);
  const { error, act } = useAction(state.reload);
  if (!state.data?.length) return state.error ? <Part title="My applications"><Problem text={state.error} /></Part> : null;
  const row = (a: MyApplication) => (
    <li key={a.member_id} className="spread">
      <span style={{ overflowWrap: "anywhere" }}><strong>{a.group_name}</strong> to {a.coop_name}: {a.status === "pending" ? "waiting for the co-op’s vote" : "not accepted"}</span>
      {a.status === "pending" && <ConfirmButton label="Withdraw" question="Withdraw this application?" yesLabel="Withdraw it"
        onConfirm={async () => { await act(() => coops.withdrawApplication(a.member_id)); }} />}
    </li>
  );
  return <Part title="My applications"><Problem text={error} /><ul className="stack" style={LIST}>{state.data.map(row)}</ul></Part>;
}

/** What a group that left still holds. */
function Former() {
  const state = useApi(() => coops.formerShares(), []);
  if (!state.data?.length) return state.error ? <Part title="Co-ops we left"><Problem text={state.error} /></Part> : null;
  const row = (f: FormerShare) => (
    <li key={`${f.coop_id}-${f.group_id}`} className="stack">
      <p style={{ overflowWrap: "anywhere" }}><strong>{f.coop_name}</strong>, left by {f.group_name}{f.left_at ? ` on ${formatDay(f.left_at)}` : ""}</p>
      {f.versions.length === 0 && <p className="small muted">Your group holds no share of a model here.</p>}
      <ul style={LIST}>{f.versions.map((v) => <li key={v.id} className="small">Version {v.version}: your group owns {percent(v.share_bps)}</li>)}</ul>
      <ul style={LIST}>{f.income.map((i, n) => <li key={n} className="small">{i.period || "Income"}: {money(i.amount_minor, i.currency)} on paper. Agora moves no money.</li>)}</ul>
      {f.copies.map((c, n) => (
        <p key={n} className="small muted">{c.waiting ? `${c.answered} of ${c.answered + c.waiting} groups said they deleted your data.` : "Every group said it deleted your data."}</p>
      ))}
    </li>
  );
  return <Part title="Co-ops we left"><ul className="stack" style={LIST}>{state.data.map(row)}</ul></Part>;
}
