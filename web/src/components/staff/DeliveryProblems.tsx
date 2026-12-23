"use client";
import Link from "next/link";
import { account } from "@/lib/api";
import { staffaudit, type DeadKind } from "@/lib/api/staffaudit";
import { useApi, useQuery } from "@/lib/useApi";
import { timeAgo } from "@/components/ui";
import { Glyph } from "@/components/Glyph";
import { Skeleton } from "@/components/kit";

/** Admin only: side effects (notifications, mail, chat or feed writes, payments) that gave up after their retries.
 * Counts by kind only: the server lists no payloads, keys or row ids, retries are on /operations. Money
 * kinds are quarantined and reconciled by hand. Hidden for everyone who is not an admin. */
export function DeliveryProblems() {
  const me = useQuery(["account", "me"], () => account.me());
  const admin = me.data?.roles.includes("admin") ?? false;
  if (!admin) return null;
  return <DeliveryCard />;
}

function DeliveryCard() {
  const q = useApi(() => staffaudit.deadOutbox());
  return (
    <section className="card stack staff-delivery" aria-labelledby="staff-delivery-h">
      <div className="spread">
        <h2 id="staff-delivery-h" className="gh"><Glyph k="report" />Delivery problems</h2>
        <span className="tag">admin</span>
      </div>
      {q.error ? <p role="alert" className="small alert alert-error">Could not load delivery problems: {q.error}
        {" "}<button type="button" className="btn btn-ghost btn-sm" onClick={q.reload}>Try again</button></p>
        : !q.data ? <Skeleton variant="line" count={2} label="Loading delivery problems" />
        : q.data.total === 0 ? <p className="small muted" role="status">Nothing stuck. Every side effect was delivered.</p>
        : (
          <>
            <p className="small muted">{q.data.total} side {q.data.total === 1 ? "effect" : "effects"} gave up after retrying. See the items and retry them in <Link href="/operations?tab=delivery">Operations</Link>.</p>
            <ul className="plain staff-delivery-list">{q.data.kinds.map((k) => <KindRow key={k.kind} k={k} />)}</ul>
          </>
        )}
    </section>
  );
}

function KindRow({ k }: { k: DeadKind }) {
  return (
    <li className="spread staff-delivery-row">
      <span><code className="small">{k.kind}</code>{k.oldest_at && <span className="small muted"> · oldest {timeAgo(k.oldest_at)}</span>}</span>
      <span className="row" style={{ gap: 8 }}>
        <strong>{k.dead}</strong>
        {k.replayable ? <span className="tag">can be retried</span> : <span className="tag tag-accent">held for manual review</span>}
      </span>
    </li>
  );
}
