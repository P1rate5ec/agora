"use client";
import Link from "next/link";
import { raceradar, type Match } from "@/lib/api/raceradar";
import { ShowMore, usePaged } from "@/lib/usePaged";
import { formatDay } from "@/lib/format";
import { toast } from "@/components/kit";
import { ConfirmButton } from "@/components/Confirm";
import { CardHead, GroupLine } from "@/components/discovery/parts";
import { Async, EmptyState, StatusTag } from "@/components/ui";

const STATE: Record<Match["status"], [string, string]> = { pending: ["pending", "Waiting"], revealed: ["accepted", "Both agreed"],
  declined: ["declined", "You said no"], closed: ["closed", "Closed"] };

export function Matches({ groupId, admin }: { groupId: string; admin: boolean }) {
  const list = usePaged((o, n) => raceradar.matches(groupId, o, n), [groupId], (m) => m.id);

  async function answer(m: Match, agree: boolean) {
    try {
      await raceradar.consent(groupId, m.id, agree);
    } catch (err) {
      toast({ message: (err as Error).message, tone: "error" });
    }
    list.reload();
  }

  return (
    <Async state={list} empty={(l) => l.length === 0} emptyState={
      <EmptyState k="bond" title="No matches" text="If you let a draft be matched and another group’s private work is close to it, both groups hear about it here, at the same time and without names." />}>
      {(rows) => (
        <><ul className="mp-list" aria-label="Matches">
          {rows.map((m) => (
            <li key={m.id} className="card mp-card">
              <CardHead title={m.draft_label || "One of your drafts"} status={<StatusTag status={STATE[m.status][0]} label={m.status === "pending" && admin && m.your_consent !== true ? "Waiting for you" : STATE[m.status][1]} />} />
              <p className="mp-meta">Found {formatDay(m.detected_at)}</p>
              {m.status === "pending" && (
                <>
                  <p>Another group is working on something close to your draft. Neither of you can see who unless both groups agree
                    by {formatDay(m.window_ends_at)}.</p>
                  {m.your_consent === true && <p className="small" role="status">You agreed. Nothing is shown unless they agree too.</p>}
                  {admin ? (
                    <div className="mp-acts">
                      {m.your_consent !== true && (
                        <ConfirmButton label="Agree to share our name" danger={false} className="btn-sm btn-primary" yesLabel="Yes, agree"
                          question="If the other group also agrees, you will see each other’s group name and admins."
                          onConfirm={() => answer(m, true)} />
                      )}
                      <ConfirmButton label="No thanks" danger={false} question="Close this match? They will not be told who you are."
                        yesLabel="Yes, close it" onConfirm={() => answer(m, false)} />
                    </div>
                  ) : <p className="small muted">A group admin answers this.</p>}
                </>
              )}
              {m.status === "revealed" && m.other_group && (
                <>
                  <GroupLine name={m.other_group.name}>agreed too</GroupLine>
                  {m.other_group.admins.length > 0 && (
                    <p>Get in touch with {m.other_group.admins.map((a, i) => (
                      <span key={a.user_id}>{i > 0 && ", "}<Link href={`/profile/${encodeURIComponent(a.user_id)}`}>{a.display_name}</Link></span>
                    ))}.</p>
                  )}
                </>
              )}
              {m.status === "declined" && <p>You said no. The other group was not told who you are.</p>}
              {m.status === "closed" && <p>This match is closed. No names were shared.</p>}
            </li>
          ))}
        </ul><ShowMore list={list} /></>
      )}
    </Async>
  );
}
