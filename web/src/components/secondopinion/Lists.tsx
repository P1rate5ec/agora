"use client";
import Link from "next/link";
import { secondopinion, type Escalation } from "@/lib/api/secondopinion";
import { ShowMore, usePaged } from "@/lib/usePaged";
import { formatAbsolute } from "@/lib/format";
import { Async, EmptyState, StatusTag } from "@/components/ui";
import { CardHead, Expander } from "@/components/discovery/parts";
import { When } from "@/lib/format/When";
import { HELPER_LABELS, STATE_LABELS, questionText } from "./labels";

function Rows({ rows, label }: { rows: Escalation[]; label: string }) {
  return (
    <ul className="mp-list" aria-label={label}>
      {rows.map((r) => (
        <li key={r.id} className="card mp-card">
          <CardHead title={<Link href={`/second-opinion/${encodeURIComponent(r.id)}`} className="so-title">{questionText(r)}</Link>}
            status={<StatusTag status={r.state} label={r.role === "candidate" && r.state !== "closed" ? "Waiting for you" : r.role === "helper" ? HELPER_LABELS[r.state] ?? STATE_LABELS[r.state] : STATE_LABELS[r.state]} />} />
          <p className="mp-meta">
            {r.role === "candidate" && r.state !== "closed" && <>{r.step === "team" ? "A teammate is asking" : "Asked as a verified expert"} · </>}
            {r.created_at && <When at={r.created_at} />}
            {r.confidential && " · confidential"}
            {r.role === "helper" && r.state === "claimed" && r.step_deadline && ` · answer by ${formatAbsolute(r.step_deadline)}`}
          </p>
        </li>
      ))}
    </ul>
  );
}

export function MyQuestions({ onAsk }: { onAsk: () => void }) {
  const list = usePaged(secondopinion.mine, [], (r) => r.id);
  return (
    <Async state={list} skeletonCount={3} empty={(d) => d.length === 0}
      emptyState={<EmptyState k="diagnose" title="No questions yet" text="Stuck on something? Ask a teammate or a verified expert." actions={[{ label: "Ask a question", onClick: onAsk }]} />}>
      {(rows) => <div className="stack"><Rows rows={rows} label="My questions" /><ShowMore list={list} /></div>}
    </Async>
  );
}

export function ToHelp({ onProfile }: { onProfile: () => void }) {
  const list = usePaged(secondopinion.inbox, [], (r) => r.id);
  return (
    <Async state={list} skeletonCount={3} empty={(d) => d.length === 0}
      emptyState={<EmptyState k="answer" title="Nothing waiting for you" text="Teammates' questions show here. To also be asked as an expert, set up your expert profile." actions={[{ label: "Expert profile", onClick: onProfile }]} />}>
      {(rows) => {
        const live = rows.filter((r) => r.role === "helper" ? r.state === "claimed" : r.state !== "closed");
        const past = rows.filter((r) => !live.includes(r));
        return (
          <div className="stack">
            {live.length > 0 ? <Rows rows={live} label="Waiting for you" />
              : <EmptyState compact k="answer" title="Nothing waiting for you" text="We tell you when someone needs your view." />}
            {past.length > 0 && <Expander label="Earlier" hint={`${past.length}${list.hasMore ? "+" : ""}`}><Rows rows={past} label="Earlier" /></Expander>}
            <ShowMore list={list} />
          </div>
        );
      }}
    </Async>
  );
}
