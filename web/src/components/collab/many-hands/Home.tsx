"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { PageHeader, StatusTag, Async, EmptyState } from "@/components/ui";
import { TabPanel, Tabs } from "@/components/kit/Tabs";
import { Notices, PreviewTag } from "@/components/FeatureScreen";
import { useApi } from "@/lib/useApi";
import { manyhands, type StudySummary } from "./api";
import { StudyForm } from "./StudyForm";
import { day, message, STATUS_LABEL, timeLeft } from "./text";

export const NOTICE = "Authorship terms are a shared statement of intent, not legal advice. Agora does not check ethics approvals.";
const href = (id: string) => `/many-hands/${encodeURIComponent(id)}`;

function StudyCard({ s }: { s: StudySummary }) {
  return (
    <li className="card stack">
      <Link href={href(s.id)}><strong>{s.title}</strong></Link>
      {s.summary && <p>{s.summary}</p>}
      <p className="small muted">
        Proposed by {s.proposer_name} · {s.labs_signed} of {s.target_labs} lab places taken · data due {day(s.deadline)} ({timeLeft(s.deadline)})
        {s.ethics_required && " · needs ethics approval"}
      </p>
    </li>
  );
}

function Find() {
  const mine = useApi(() => manyhands.mine(), []);
  const first = useApi(() => manyhands.open(0), []);
  const [more, setMore] = useState<StudySummary[]>([]);
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function loadMore() {
    try {
      const next = await manyhands.open((first.data?.length ?? 0) + more.length);
      setMore((m) => [...m, ...next]);
      setDone(next.length < 20);
      setError(null);
    } catch (e) { setError(message(e)); }
  }
  return (
    <div className="stack">
      {!!mine.data?.invites.length && (
        <section className="stack" aria-labelledby="mh-invites">
          <h2 id="mh-invites" className="gh">Invitations for you</h2>
          <ul className="stack" style={{ listStyle: "none", padding: 0 }}>
            {mine.data.invites.map((i) => (
              <li key={i.study_id} className="card unread stack">
                <Link href={href(i.study_id)}><strong>{i.title}</strong></Link>
                <p className="small muted">{i.why ? `Why you: ${i.why} · ` : ""}data due {day(i.deadline)}</p>
              </li>
            ))}
          </ul>
        </section>
      )}
      <h2 className="gh">Studies looking for labs</h2>
      <Async state={first} empty={(d) => d.length === 0}
        emptyState={<EmptyState title="No open studies" text="When someone opens a study to labs, it appears here." />}>
        {(list) => (
          <>
            <ul className="stack" style={{ listStyle: "none", padding: 0 }}>{[...list, ...more].map((s) => <StudyCard key={s.id} s={s} />)}</ul>
            {list.length >= 20 && !done && <button type="button" className="btn" onClick={loadMore}>Load more</button>}
          </>
        )}
      </Async>
      {error && <p className="alert" role="alert">{error}</p>}
    </div>
  );
}

function MyStudies({ onNew }: { onNew: () => void }) {
  const mine = useApi(() => manyhands.mine(), []);
  return (
    <Async state={mine} empty={(m) => !m.proposed.length && !m.labs.length}
      emptyState={<EmptyState title="Nothing yet" text="Studies you propose or sign up for appear here." actions={[{ label: "Propose a study", onClick: onNew }]} />}>
      {(m) => (
        <div className="stack">
          {!!m.proposed.length && <h2 className="gh">You proposed</h2>}
          <ul className="stack" style={{ listStyle: "none", padding: 0 }}>
            {m.proposed.map((s) => (
              <li key={s.id} className="card spread">
                <span><Link href={href(s.id)}><strong>{s.title}</strong></Link>
                  <span className="small muted"> · {s.labs_signed} of {s.target_labs} labs · due {day(s.deadline)}</span></span>
                <StatusTag status={s.status} label={STATUS_LABEL[s.status]} />
              </li>
            ))}
          </ul>
          {!!m.labs.length && <h2 className="gh">Your labs</h2>}
          <ul className="stack" style={{ listStyle: "none", padding: 0 }}>
            {m.labs.map((l) => {
              const todo = l.signer && l.status === "accepted" && (l.study_status === "recruiting" || l.study_status === "closed");
              return (
                <li key={l.lab_id} className={`card spread${todo ? " unread" : ""}`}>
                  <span><Link href={href(l.study_id)}><strong>{l.title}</strong></Link>
                    <span className="small muted"> · {l.lab_name} · {todo ? `your data is due ${day(l.deadline)}` : l.status === "submitted" ? "data sealed" : l.status === "dropped" ? "withdrew" : "signed"}</span></span>
                  <StatusTag status={l.study_status} label={STATUS_LABEL[l.study_status]} />
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </Async>
  );
}

export function ManyHandsHome() {
  const router = useRouter();
  const [tab, setTab] = useState("find");
  return (
    <>
      <PageHeader title="Many Hands" subtitle="One exact protocol, many labs. Data stays sealed until it is all in, and authorship is agreed first." actions={<PreviewTag />} />
      <Tabs base="mh" label="Many Hands" value={tab} onChange={setTab}
        items={[{ id: "find", label: "Find" }, { id: "mine", label: "Mine" }, { id: "new", label: "New study" }]} />
      <Notices items={[NOTICE]} />
      <TabPanel base="mh" id={tab}>
        {tab === "find" && <Find />}
        {tab === "mine" && <MyStudies onNew={() => setTab("new")} />}
        {tab === "new" && <StudyForm onSaved={(s) => router.push(href(s.id))} />}
      </TabPanel>
    </>
  );
}
