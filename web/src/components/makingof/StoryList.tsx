"use client";
import Link from "next/link";
import { YourTurn } from "@/components/kit";
import { makingof } from "@/lib/api/makingof";
import { useApi } from "@/lib/useApi";
import { formatDay } from "@/lib/format";
import { Async, EmptyState, StatusTag } from "@/components/ui";
import { STATUS_LABEL } from "./status";

export function StoryList() {
  const list = useApi(() => makingof.list(), []);
  return (
    <section aria-labelledby="mo-list" className="stack">
      <h2 id="mo-list" className="gh">Your stories</h2>
      <Async state={list}>
        {(rows) => rows.length === 0 ? <EmptyState k="craft" text="No stories yet. Draft one from your group's record above." /> : (
          <ul className="stack plain">
            {rows.map((s) => (
              <li key={s.id} className="card">
                <div className="spread">
                  <h3 style={{ overflowWrap: "anywhere", minWidth: 0 }}><Link href={`/making-of/${encodeURIComponent(s.id)}`}>{s.title}</Link></h3>
                  <span className="row">
                    {s.waiting_for_me && <YourTurn>Needs your approval</YourTurn>}
                    <StatusTag status={s.status} label={STATUS_LABEL[s.status]} />
                  </span>
                </div>
                <p className="small muted" style={{ margin: 0 }}>
                  {s.group_name}{s.created_at ? `, started ${formatDay(s.created_at)}` : ""}
                  {s.status === "draft" && s.waiting_count > 0 ? `, waiting for ${s.waiting_count} ${s.waiting_count === 1 ? "person" : "people"}` : ""}
                </p>
              </li>
            ))}
          </ul>
        )}
      </Async>
    </section>
  );
}
