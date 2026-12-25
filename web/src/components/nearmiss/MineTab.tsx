"use client";
import { nearmiss, type Report } from "@/lib/api/nearmiss";
import { useApi } from "@/lib/useApi";
import { toast } from "@/components/kit";
import { ConfirmButton } from "@/components/Confirm";
import { Async, EmptyState, StatusTag } from "@/components/ui";
import { RuleList } from "./TestsTab";

const STATE: Record<Report["status"], string> = { waiting: "Waiting for a batch", shared: "Shared", removed: "Removed by Agora", withdrawn: "Withdrawn" };

export function MineTab({ groupId, admin }: { groupId: string; admin: boolean }) {
  const state = useApi(async () => ({ reports: await nearmiss.mine(groupId), pools: await nearmiss.pools(groupId) }), [groupId]);

  async function withdraw(id: string) {
    try {
      await nearmiss.withdraw(id);
      toast("Deleted.");
    } catch (err) {
      toast({ message: (err as Error).message, tone: "error" });
    }
    state.reload();
  }

  return (
    <Async state={state} empty={(d) => d.reports.length === 0} emptyState={
      <EmptyState k="write" title="Nothing shared yet" text="Near-misses your group shares are listed here, with how other teams did on them." />}>
      {(d) => (
        <>
          {d.pools.map((p) => (
            <p key={p.id} className="notice">
              {p.name}: {p.released ? "open." : `${p.contributing_teams} of ${p.k} teams have shared. Tests appear once ${p.k} have.`}
            </p>
          ))}
          <ul className="nmr-list" aria-label="Your group’s near-misses">
            {d.reports.map((r) => (
              <li key={r.id} className="card stack">
                <div className="row"><h3 className="nmr-title">{r.title}</h3><StatusTag status={r.status === "shared" ? "accepted" : "pending"} label={STATE[r.status]} /></div>
                <p>{r.did_wrong}</p>
                <p className="small">{r.other_teams_ran === null
                  ? `Results from other teams appear in groups of ${r.counts_hidden_below}.`
                  : `${r.other_teams_also_fail} of ${r.other_teams_ran} other teams also failed it.`}</p>
                <details><summary>The shared test</summary><blockquote className="nmr-quote">{r.test.prompt}</blockquote><RuleList rules={r.test.property} /></details>
                {(admin || r.filed_by_me) && (
                  <div className="row">
                    <ConfirmButton label="Delete" question="Delete it here and for everyone who can see the test?" yesLabel="Delete it" onConfirm={() => withdraw(r.id)} />
                  </div>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
    </Async>
  );
}
