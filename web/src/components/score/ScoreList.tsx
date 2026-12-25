"use client";
import Link from "next/link";
import { score } from "@/lib/api/score";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { EmptyState } from "@/components/kit";
import { TurnTag } from "@/components/trustchecks/parts";
import { When } from "@/lib/format/When";
import { nameOf, otherSide, STATUS } from "./words";

export function ScoreList({ onNew }: { onNew: () => void }) {
  const list = useApi(() => score.list(), []);
  return (
    <Async state={list} skeleton="row" skeletonCount={3} empty={(d) => !d.length}
      emptyState={<EmptyState glyph="point" title="No scores yet" text="Start one when one group has a model and another has data to test it on." actions={[{ label: "New score", onClick: onNew }]} />}>
      {(rows) => (
        <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }}>
          {[...rows].sort((a, b) => Number(b.your_turn) - Number(a.your_turn)).map((p) => (
            <li key={p.id}>
              <Link href={`/score/${encodeURIComponent(p.id)}`} className={`card spread${p.your_turn ? " unread" : ""}`}>
                <span className="stack" style={{ gap: 4, minWidth: 0 }}>
                  <strong style={{ overflowWrap: "anywhere" }}>{p.title}</strong>
                  <span className="small muted">With {nameOf(p, otherSide(p.your_side ?? "model"))} · {STATUS[p.status]} · <When at={p.created_at} /></span>
                </span>
                <TurnTag yours={p.your_turn} waiting={p.waiting_for.length > 0} over={STATUS[p.status]} />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Async>
  );
}
