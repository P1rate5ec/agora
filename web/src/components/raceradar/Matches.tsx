"use client";
import Link from "next/link";
import { raceradar, type Match } from "@/lib/api/raceradar";
import { useApi } from "@/lib/useApi";
import { formatDay } from "@/lib/format";
import { toast } from "@/components/kit";
import { ConfirmButton } from "@/components/Confirm";
import { Async, EmptyState } from "@/components/ui";

export function Matches({ groupId, admin }: { groupId: string; admin: boolean }) {
  const state = useApi(() => raceradar.matches(groupId), [groupId]);

  async function answer(m: Match, agree: boolean) {
    try {
      await raceradar.consent(groupId, m.id, agree);
    } catch (err) {
      toast({ message: (err as Error).message, tone: "error" });
    }
    state.reload();
  }

  return (
    <Async state={state} empty={(l) => l.length === 0} emptyState={
      <EmptyState k="bond" title="No matches" text="If you let a draft be matched and another group’s private work is close to it, both groups hear about it here, at the same time and without names." />}>
      {(list) => (
        <ul className="nmr-list" aria-label="Matches">
          {list.map((m) => (
            <li key={m.id} className="card stack">
              <h3 className="nmr-title">Your draft {m.draft_label ? `“${m.draft_label}”` : ""}</h3>
              <p className="small muted">Found {formatDay(m.detected_at)}</p>
              {m.status === "pending" && (
                <>
                  <p>Another group is working on something close to it. Neither of you can see who unless both groups agree
                    by {formatDay(m.window_ends_at)}.</p>
                  {m.your_consent === true && <p className="small" role="status">You agreed. Nothing is shown unless they agree too.</p>}
                  {admin ? (
                    <div className="row">
                      {m.your_consent !== true && (
                        <ConfirmButton label="Agree to share our name" danger={false} yesLabel="Yes, agree"
                          question="If the other group also agrees, you will see each other’s group name and admins."
                          onConfirm={() => answer(m, true)} />
                      )}
                      <ConfirmButton label="No thanks" question="Close this match? They will not be told who you are."
                        yesLabel="Yes, close it" onConfirm={() => answer(m, false)} />
                    </div>
                  ) : <p className="small muted">A group admin answers this.</p>}
                </>
              )}
              {m.status === "revealed" && m.other_group && (
                <>
                  <p>Both groups agreed. The other group is <strong>{m.other_group.name}</strong>.</p>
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
        </ul>
      )}
    </Async>
  );
}
