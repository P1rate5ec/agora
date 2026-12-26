"use client";
import { nearmiss, type Report } from "@/lib/api/nearmiss";
import { useApi } from "@/lib/useApi";
import { ShowMore, usePaged } from "@/lib/usePaged";
import { toast } from "@/components/kit";
import { ConfirmButton } from "@/components/Confirm";
import { CardHead, Expander, PlainText } from "@/components/discovery/parts";
import { Async, EmptyState, StatusTag } from "@/components/ui";
import { RuleList } from "./TestsTab";

const STATE: Record<Report["status"], string> = { waiting: "Not out yet", shared: "Shared", removed: "Removed by Agora", withdrawn: "Withdrawn" };

export function MineTab({ groupId, admin }: { groupId: string; admin: boolean }) {
  const list = usePaged((o, n) => nearmiss.mine(groupId, o, n), [groupId], (r) => r.id);
  const pools = useApi(() => nearmiss.pools(groupId), [groupId]);

  async function withdraw(id: string) {
    try {
      await nearmiss.withdraw(id);
      toast("Deleted.");
    } catch (err) {
      toast({ message: (err as Error).message, tone: "error" });
    }
    list.reload();
    pools.reload();
  }

  return (
    <Async state={list} empty={(d) => d.length === 0} emptyState={
      <EmptyState k="write" title="Nothing shared yet" text="Near-misses your group shares are listed here, with how other teams did on them." />}>
      {(rows) => (
        <>
          {(pools.data ?? []).map((p) => (
            <p key={p.id} className="notice">
              <strong>{p.name}</strong>: {p.released ? "open, tests are out." : `${p.contributing_teams} of ${p.k} teams so far. Tests come out once ${p.k} have shared. Another team is counted a day after it shares.`}
            </p>
          ))}
          <ul className="mp-list" aria-label="Your group’s near-misses">
            {rows.map((r) => (
              <li key={r.id} className="card mp-card">
                <CardHead title={r.title} status={<StatusTag status={r.status === "shared" ? "accepted" : r.status === "waiting" ? "pending" : "closed"} label={STATE[r.status]} />} />
                <PlainText text={r.did_wrong} />
                <p className="mp-meta">{r.other_teams_ran === null
                  ? `You see how other teams did once ${r.counts_hidden_below} of them have tried it.`
                  : `${r.other_teams_also_fail} of ${r.other_teams_ran} other teams also failed it.`}</p>
                <Expander label="The shared test"><blockquote className="nmr-quote">{r.test.prompt}</blockquote><RuleList rules={r.test.property} /></Expander>
                {(admin || r.filed_by_me) && (
                  <div className="mp-acts">
                    <ConfirmButton label="Delete" question="Delete it here and for everyone who can see the test?" yesLabel="Delete it" onConfirm={() => withdraw(r.id)} />
                  </div>
                )}
              </li>
            ))}
          </ul>
          <ShowMore list={list} />
        </>
      )}
    </Async>
  );
}
