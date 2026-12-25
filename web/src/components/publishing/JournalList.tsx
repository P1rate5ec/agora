"use client";
import Link from "next/link";
import type { JournalRow } from "@/lib/api/publishing";
import { EmptyState } from "@/components/ui";
import { BOARD } from "./words";

/** Journals run by members. The list is loaded by the page, which only shows this tab when journals are switched on. */
export function JournalList({ rows }: { rows: JournalRow[] }) {
  if (!rows.length) return <EmptyState k="edition" title="No journals yet" text="A journal here picks papers that are already public and reviewed. Agora staff set one up together with its editors." />;
  return (
    <div className="stack">
      <p className="muted">These journals choose from papers that are already public and reviewed here. Each has its own editors, who decide in writing.</p>
      <ul className="pub-card-list" aria-label="Journals">
        {rows.map((j) => (
          <li key={j.id} className="card">
            <div className="spread">
              <h2 className="pub-h"><Link href={`/publishing/journals/${encodeURIComponent(j.id)}`}>{j.name}</Link></h2>
              {j.status !== "active" && <span className="tag">{j.status === "setup" ? "Being set up" : "Paused"}</span>}
            </div>
            {j.description && <p className="pub-plain">{j.description}</p>}
            <p className="small muted">{j.field} · {j.articles} {j.articles === 1 ? "article" : "articles"}{j.my_role && !j.my_invitation_open ? ` · you are ${BOARD[j.my_role].toLowerCase()}` : ""}</p>
            {j.my_invitation_open && <p><strong>You are invited to its board. Open the journal to answer.</strong></p>}
          </li>
        ))}
      </ul>
    </div>
  );
}
