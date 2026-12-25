"use client";
import Link from "next/link";
import { referee } from "@/lib/api/referee";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { EmptyState } from "@/components/kit";
import { TurnTag } from "@/components/trustchecks/parts";
import { When } from "@/lib/format/When";
import { otherName, STATUS } from "./words";

export function RefereeList({ onNew }: { onNew: () => void }) {
  const list = useApi(() => referee.list(), []);
  return (
    <Async state={list} skeleton="row" skeletonCount={3} empty={(d) => !d.length}
      emptyState={<EmptyState glyph="forget" title="No checks yet" text="Start one when you and somebody else each have something you do not want to show first." actions={[{ label: "New check", onClick: onNew }]} />}>
      {(rows) => (
        <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }}>
          {[...rows].sort((a, b) => Number(b.your_turn) - Number(a.your_turn)).map((s) => (
            <li key={s.session_id}>
              <Link href={`/forgetful-referee/${encodeURIComponent(s.session_id)}`} className={`card spread${s.your_turn ? " unread" : ""}`}>
                <span className="stack" style={{ gap: 4, minWidth: 0 }}>
                  <strong>With {otherName(s)}</strong>
                  <span className="small muted">{STATUS[s.status]}{s.purpose ? `: ${s.purpose}` : ""} · <When at={s.created_at} /></span>
                </span>
                <TurnTag yours={s.your_turn} waiting={s.waiting_for.length > 0} over={STATUS[s.status]} />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Async>
  );
}
