"use client";
// Staff: the moderation log (who did what to which report, appeal or account, newest first) and lifting a ban, which
// takes two staff members: the first proposes, a different one confirms.
import { useState } from "react";
import { moderation, type ModAuditRow } from "@/lib/api/moderation";
import { ApiError } from "@/lib/api/http";
import { useApi } from "@/lib/useApi";
import { needsStaffStepUp } from "@/lib/auth/stepUp";
import { StaffStepUp } from "@/components/StaffStepUp";
import { timeAgo } from "@/components/ui";
import { EmptyState, ErrorState, Skeleton } from "@/components/kit";

const PAGE = 50;

export function ModerationLog() {
  const [rows, setRows] = useState<ModAuditRow[]>([]);
  const [more, setMore] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [moreErr, setMoreErr] = useState(false);
  const q = useApi(async () => {
    const first = await moderation.audit(PAGE, 0);
    setRows(first);
    setMore(first.length === PAGE);
    return first;
  });
  async function loadMore() {
    setLoadingMore(true);
    setMoreErr(false);
    try {
      const next = await moderation.audit(PAGE, rows.length);
      setRows((cur) => [...cur, ...next]);
      setMore(next.length === PAGE);
    } catch {
      setMoreErr(true);
    } finally {
      setLoadingMore(false);
    }
  }
  return (
    <div className="stack">
      <LiftBan />
      <section className="card stack" aria-labelledby="modlog-h">
        <h2 id="modlog-h" className="gh">Moderation log</h2>
        {q.error ? <ErrorState compact message="Could not load the log." onRetry={q.reload} />
          : q.loading || !q.data ? <Skeleton variant="line" count={4} label="Loading the log" />
            : rows.length === 0 ? <EmptyState compact glyph="report" title="Nothing logged yet" />
              : (
                <>
                  <ul className="plain stack" aria-label="Moderation log" style={{ gap: 6 }}>
                    {rows.map((r) => (
                      <li key={r.id} className="spread small">
                        <span><code>{r.action}</code> on {r.subject_type} <code>{r.subject_id}</code> by <code>{r.actor_id}</code></span>
                        <span className="muted">{timeAgo(r.created_at)}</span>
                      </li>
                    ))}
                  </ul>
                  {moreErr && <p role="alert" className="alert alert-error small">Could not load more. Try again.</p>}
                  {more && <button type="button" className="btn btn-sm" disabled={loadingMore} onClick={() => void loadMore()}>{loadingMore ? "Loading…" : "Show older entries"}</button>}
                </>
              )}
      </section>
    </div>
  );
}

function LiftBan() {
  const [id, setId] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [stepUp, setStepUp] = useState(false);
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const userId = id.trim();
    if (!userId) {
      setErr("Paste the member id of the banned account.");
      return;
    }
    setBusy(true);
    setErr(null);
    setMsg(null);
    try {
      const out = await moderation.unban(userId);
      setMsg(out.status === "active" ? "The ban is lifted. The account can sign in again."
        : "Proposed. A different moderator (or an admin) must confirm before the ban is lifted.");
      setId("");
    } catch (e2) {
      if (needsStaffStepUp(e2)) setStepUp(true);
      else if (e2 instanceof ApiError && e2.status === 404) setErr("No account with that member id.");
      else if (e2 instanceof ApiError && e2.status === 409) setErr("This account is not banned, or you already proposed lifting it.");
      else if (e2 instanceof ApiError && e2.status === 403) setErr("A different staff member must confirm this one.");
      else setErr("Could not do that. Try again.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="card stack" aria-labelledby="liftban-h" onSubmit={(e) => void submit(e)}>
      <h2 id="liftban-h" className="gh">Lift a ban</h2>
      <p className="small muted" style={{ margin: 0 }}>Takes two staff members: one proposes, a different one confirms by entering the same member id.</p>
      <div className="field">
        <label htmlFor="liftban-id">Member id</label>
        <input id="liftban-id" value={id} onChange={(e) => setId(e.target.value)} maxLength={64} autoComplete="off" />
      </div>
      {stepUp && <StaffStepUp />}
      {msg && <p role="status" className="alert" style={{ margin: 0 }}>{msg}</p>}
      {err && <p role="alert" className="alert alert-error" style={{ margin: 0 }}>{err}</p>}
      <div className="row"><button type="submit" className="btn btn-sm" disabled={busy}>{busy ? "Working…" : "Propose or confirm"}</button></div>
    </form>
  );
}
