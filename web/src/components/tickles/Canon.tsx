"use client";
import { useState } from "react";
import { tickles, type CanonEntry, type Tickle } from "@/lib/api/tickles";
import { AiLabel } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { Chips } from "@/components/kit";
import { useAction } from "@/components/settleit/parts";
import { Report } from "./parts";

/** The entries read as one line of the story: the main line, or a branch (its trunk up to the fork, then its own). */
export function lineOf(t: Pick<Tickle, "canon" | "branches">, branchId: string | null): CanonEntry[] {
  const all = t.canon ?? [];
  const upTo = (id: string | null, limit: number): CanonEntry[] => {
    const own = all.filter((c) => c.branch_id === id && c.position <= limit);
    const branch = id ? t.branches?.find((b) => b.id === id) : undefined;
    const fork = branch && all.find((c) => c.id === branch.from_canon_id);
    return fork ? [...upTo(fork.branch_id, fork.position), ...own] : own;
  };
  return upTo(branchId, Number.MAX_SAFE_INTEGER);
}

export type Compose = { mode: "add" | "fork" | "rewrite"; branchId: string | null; entry?: CanonEntry };

export function Canon({ t, branch, onBranch, onCompose, onMore, reload }: {
  t: Tickle; onMore?: () => Promise<void>; branch: string | null; onBranch: (id: string | null) => void; onCompose: (c: Compose) => void; reload: () => void;
}) {
  const { run, problem } = useAction(reload);
  const { run: page, busy, problem: pageProblem } = useAction(() => {});
  const [open, setOpen] = useState<string | null>(null);
  const line = lineOf(t, branch);
  const left = (t.canon_total ?? 0) - (t.canon?.length ?? 0);
  return (
    <section aria-labelledby="canon-h" className="card stack">
      <h2 id="canon-h">Canon</h2>
      {!!t.branches?.length && (
        <Chips label="Version of the canon" value={branch ?? "main"} onChange={(v) => onBranch(v === "main" ? null : v)}
          items={[{ id: "main", label: "Main line" }, ...t.branches.map((b) => ({ id: b.id, label: b.name }))]} />
      )}
      {problem}{pageProblem}
      {line.length ? (
        <ol className="stack">
          {line.map((c) => (
            <li key={c.id}>
              {c.removed ? <p className="muted">Removed by a group admin or moderator.</p>
                : c.hidden ? <p className="muted">Hidden: written by someone you have blocked or who blocked you.</p> : (
                  <>
                    <p className="settle-pre">{c.by_agent && <><AiLabel />{" "}</>}{c.text}</p>
                    <div className="row">
                      <span className="small muted">{c.author_id === "deleted" ? "Deleted account" : c.author_name || "A member"}{c.revision > 1 ? ` · version ${c.revision}` : ""}</span>
                      <button type="button" className="btn btn-sm btn-ghost" aria-expanded={open === c.id} aria-label={`More for entry ${c.position}`} onClick={() => setOpen(open === c.id ? null : c.id)}>More</button>
                    </div>
                    {open === c.id && (
                      <div className="stack">
                        <div className="row">
                          {!t.archived && <>
                            <button type="button" className="btn btn-sm" onClick={() => onCompose({ mode: "fork", branchId: null, entry: c })}>Branch from here</button>
                            <button type="button" className="btn btn-sm" onClick={() => onCompose({ mode: "rewrite", branchId: null, entry: c })}>Suggest a rewrite</button>
                          </>}
                          {t.can_moderate && <ConfirmButton label="Remove" question="Remove this entry for everyone?" yesLabel="Remove" onConfirm={async () => { await run(() => tickles.takeDown("canon", c.id)); }} />}
                          <Report target="canon" id={c.id} what={`entry ${c.position}`} />
                        </div>
                        {c.history.map((h) => <p key={h.revision} className="small muted settle-pre">Version {h.revision}: {h.text}</p>)}
                      </div>
                    )}
                  </>
                )}
            </li>
          ))}
        </ol>
      ) : <p className="muted">{left > 0 ? "No entry of this version is in the part shown so far." : "Nothing accepted yet."}</p>}
      {left > 0 && onMore && (
        <div className="row">
          <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void page(onMore)}>{busy ? "Loading…" : "Show more entries"}</button>
          <span className="small muted">{t.canon!.length} of {t.canon_total} entries shown</span>
        </div>
      )}
      <p className="small muted">A proposal joins when {t.threshold} of the group&rsquo;s {t.member_count} members vote yes, with more yes than no. This is the group&rsquo;s shared fiction or speculation, not fact.</p>
    </section>
  );
}
