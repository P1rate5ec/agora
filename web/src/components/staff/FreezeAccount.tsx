"use client";
// Staff, for one member: the emergency freeze. One staff member pauses the account at once for a fixed time; a second
// one must confirm a suspension to keep it closed. The server decides who may do it and how often.
import { staffSafety } from "@/lib/api/staffSafety";
import { Id, StaffAction, StaffPanel, useStaffList } from "./staffKit";

const WHO = { off: "It is switched off on this server.", admin: "Only an admin can start one here.", moderator: "" } as const;

export function untilText(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function FreezeAccount({ userId }: { userId: string }) {
  const state = useStaffList(() => staffSafety.freezeStatus());
  return (
    <StaffPanel title="Emergency freeze" state={state}
      note="For when members need protection right now. It ends by itself; keeping the account closed takes a second staff member.">
      {(s) => (
        <>
          <p className="small flush">{s.allowed
            ? s.left_today > 0 ? `Lasts ${s.hours} hours. You can start ${s.left_today} more today.` : "You used all your freezes for today. Ask another staff member."
            : WHO[s.who] || "You cannot start one."}</p>
          <div className="row">
            <StaffAction label="Freeze account" title="Freeze this account now?" confirm="Freeze it" danger reason maxReason={2000}
              reasonLabel="Reason (the member reads this)" disabled={!s.allowed || s.left_today < 1}
              effect={<>
                <p>Member <Id>{userId}</Id> is signed out everywhere and can&apos;t post, message or contact anyone for {s.hours} hours. Their posts and profile are hidden and come back afterwards. Chat messages they already sent stay.</p>
                <p>They are told why by e-mail and can appeal. A suspension is proposed at the same time: another staff member can confirm it under Reports.</p>
              </>}
              run={async (v) => `Frozen until ${untilText((await staffSafety.freeze(userId, v.reason!)).until)}. The member was told.`} onDone={state.reload} />
            <StaffAction label="Lift freeze" title="Lift the freeze?" confirm="Lift it" fields={[{ name: "note", label: "Note for the staff log", maxLength: 500 }]}
              effect={<p>Member <Id>{userId}</Id> can use Agora again right away.</p>}
              run={async (v) => { await staffSafety.unfreeze(userId, v.note); return "Lifted. The member was told."; }} />
          </div>
        </>
      )}
    </StaffPanel>
  );
}
