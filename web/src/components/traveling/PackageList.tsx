"use client";
import Link from "next/link";
import { traveling } from "@/lib/api/traveling";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { EmptyState } from "@/components/kit";
import { TurnTag } from "@/components/trustchecks/parts";
import { When } from "@/lib/format/When";
import { otherName, STATUS } from "./words";

export function PackageList({ onNew }: { onNew: () => void }) {
  const list = useApi(() => traveling.list(), []);
  return (
    <Async state={list} skeleton="row" skeletonCount={3} empty={(d) => !d.length}
      emptyState={<EmptyState glyph="travel" title="No requests yet" text="Send your code to a group's data, or offer your group's data so others can send code to it." actions={[{ label: "Send an analysis", onClick: onNew }]} />}>
      {(rows) => (
        <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }}>
          {[...rows].sort((a, b) => Number(b.your_turn) - Number(a.your_turn)).map((p) => (
            <li key={p.package_id}>
              <Link href={`/traveling-analysis/${encodeURIComponent(p.package_id)}`} className={`card spread${p.your_turn ? " unread" : ""}`}>
                <span className="stack" style={{ gap: 4, minWidth: 0 }}>
                  <strong style={{ overflowWrap: "anywhere" }}>{p.title}</strong>
                  <span className="small muted">{p.viewer_role === "requester" ? "You sent it to" : "From"} {otherName(p)}{p.dataset_title ? ` · ${p.dataset_title}` : ""} · <When at={p.created_at} /></span>
                </span>
                <TurnTag yours={p.your_turn} waiting={!!p.waiting_for} over={STATUS[p.status]} />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Async>
  );
}
