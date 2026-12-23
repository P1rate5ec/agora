"use client";
// Staff, for one member: is their chat and feed account in line with Agora (and a new try), a new age check, the
// Bombadil nod, and taking back one reputation award. Each asks first and is written to the staff log.
import { staffOps, type EngineState } from "@/lib/api/staffOps";
import { useQuery } from "@/lib/useApi";
import { account } from "@/lib/api";
import { Id, StaffAction, StaffPanel, StaffRow, StaffRows, useStaffList, useStaffRole } from "./staffKit";

const STATE: Record<EngineState["state"], string> = {
  in_sync: "in line with Agora", pending: "an update is on its way", dead: "an update failed for good", no_account: "no account there",
};

export function MemberRepairs({ userId }: { userId: string }) {
  const { admin } = useStaffRole();
  const me = useQuery(["account", "me"], () => account.me());
  const own = me.data?.user_id === userId;
  return (
    <>
      <Engines userId={userId} admin={admin} />
      <StaffPanel title="Age check and reputation">
        <StaffRows label="Age check and reputation">
          <StaffRow title={<strong>Ask for the birth date again</strong>} meta={own ? "You cannot reset your own age check." : "For a member who made a mistake, or when you doubt the first answer."}
            actions={<StaffAction label="Reset age check" title="Reset the age check?" confirm="Reset it" danger reason disabled={own}
              effect={<p>Member <Id>{userId}</Id> must enter their birth date again, and most of Agora stays closed to them until they do. Nothing they made is deleted.</p>}
              run={async (v) => { await staffOps.resetAgeCheck(userId, v.reason!); return "Reset. The member is asked for their birth date on their next visit."; }} />} />
          {admin && (
            <StaffRow title={<strong>Bombadil nod</strong>} meta="Opens the last ranks. Without it, a member's rank stops just below them, whatever their points."
              actions={<>
                <StaffAction label="Take back" name="Take back the nod" title="Take back the nod?" confirm="Take back" effect={<p>Member <Id>{userId}</Id> can no longer hold the last ranks. Their points stay.</p>}
                  run={async () => { await staffOps.setNod(userId, false); return "The nod was taken back."; }} />
                <StaffAction label="Give" name="Give the nod" title="Give the nod?" confirm="Give it" primary effect={<p>Member <Id>{userId}</Id> can reach the last ranks once they have the points. It gives no points.</p>}
                  run={async () => { await staffOps.setNod(userId, true); return "The nod is given."; }} />
              </>} />
          )}
          <StaffRow title={<strong>Take back an award</strong>} meta="For an award one member gave another that broke the rules. You need the award's id."
            actions={<StaffAction label="Take back award" title="Take back this award?" confirm="Take back" danger reason
              effect={<p>The award is removed and the points it gave are taken back. It stays in the record as taken back by staff.</p>}
              fields={[{ name: "award", label: "Award id", required: true, maxLength: 64 }]}
              run={async (v) => { await staffOps.revokeAward(v.award!, v.reason!); return "The award was taken back."; }} />} />
        </StaffRows>
      </StaffPanel>
    </>
  );
}

function Engines({ userId, admin }: { userId: string; admin: boolean }) {
  const q = useStaffList(() => staffOps.engines(userId), [userId]);
  const line = (name: string, s: EngineState) => (
    <StaffRow title={<><strong>{name}</strong>: {STATE[s.state] ?? s.state}</>} tags={s.state === "dead" && <span className="tag tag-accent">needs a new try</span>}
      meta={s.error || s.attempts ? <>{s.attempts ? `${s.attempts} tries` : ""}{s.error && <> · <code>{s.error}</code></>}</> : undefined} />
  );
  return (
    <StaffPanel title="Chat and feed account" state={{ ...q, off: false, error: q.error || q.off }} note="Whether bans, closures and names have reached the chat and feed servers."
      actions={admin && q.data && (
        <StaffAction label="Send state again" title="Send this account's state again?" confirm="Send again"
          effect={<p>Agora tells chat and feed again whether member <Id>{userId}</Id> may be active there. A banned or closed account is shut there as well; an active one is opened. Nothing is deleted.</p>}
          run={async () => ((await staffOps.resyncEngines(userId)).in_sync ? "Chat and feed are in line with Agora." : "Sent. It can take a minute: refresh to see the result.")} onDone={q.reload} />
      )}>
      {(d) => <StaffRows label="Chat and feed account">{line("Chat", d.chat)}{line("Feed", d.feed)}</StaffRows>}
    </StaffPanel>
  );
}
