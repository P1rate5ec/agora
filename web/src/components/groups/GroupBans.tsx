"use client";
// Admin: people banned from the group, and lifting a ban (third-pass N14: the group remembers removals and bans).
// Removing and banning are per-member actions in the members sheet (MemberActions), each behind a confirmation.
import { useState } from "react";
import { groups } from "@/lib/api/groups";
import { useApi } from "@/lib/useApi";
import { Avatar, EmptyState, ErrorState, Skeleton } from "@/components/kit";
import "@/styles/chats.css";

function errText(e: unknown, fallback: string): string {
  return e instanceof Error ? e.message : fallback;
}

export function GroupBans({ groupId, reloadKey = 0 }: { groupId: string; reloadKey?: number }) {
  const bans = useApi(() => groups.bans(groupId), [groupId, reloadKey]);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  async function unban(userId: string, name: string) {
    try {
      await groups.unban(groupId, userId);
      setMsg({ ok: true, text: `Ban lifted for ${name}. They can be invited again by an admin.` });
      bans.reload();
    } catch (err) {
      setMsg({ ok: false, text: errText(err, "Could not lift the ban") });
    }
  }

  return (
    <div className="stack">
      {bans.error ? <ErrorState compact message={`Could not load bans: ${bans.error}`} onRetry={bans.reload} />
        : bans.loading && !bans.data ? <Skeleton variant="row" count={2} />
          : (bans.data ?? []).length === 0 ? <EmptyState compact glyph="block" title="Nobody is banned" text="To ban someone, open Members and use the menu next to their name." />
            : (
              <ul className="mlist" aria-label="Banned people">
                {bans.data!.map((b) => (
                  <li key={b.user_id} className="mrow">
                    <Avatar name={b.display_name} userId={b.user_id} size="md" />
                    <span className="mrow-name"><strong>{b.display_name}</strong></span>
                    <button type="button" className="btn btn-sm" onClick={() => unban(b.user_id, b.display_name)} aria-label={`Lift ban for ${b.display_name}`}>Lift ban</button>
                  </li>
                ))}
              </ul>
            )}
      {msg && <p role={msg.ok ? "status" : "alert"} className={msg.ok ? "small" : "small alert-error"}>{msg.text}</p>}
    </div>
  );
}
