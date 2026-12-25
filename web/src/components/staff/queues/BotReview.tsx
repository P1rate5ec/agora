"use client";
// Moderators: public third-party bots. Check them, or stop one at once.
import { bots } from "@/lib/api";
import type { ReviewBot } from "@/lib/api/bots";
import { formatAbsolute } from "@/lib/format";
import { StaffAction, StaffPanel, StaffRow, StaffRows, useStaffList } from "../staffKit";

export function BotReview() {
  const q = useStaffList(bots.reviewQueue);
  return (
    <StaffPanel title="Bots run by outsiders" state={q} isEmpty={(d) => d.length === 0} empty="No public bot to check." note="Look at what it says it does and where it sends messages.">
      {(list) => (
        <StaffRows label="Bots run by outsiders">
          {list.map((b) => <Row key={b.id} b={b} reload={q.reload} />)}
        </StaffRows>
      )}
    </StaffPanel>
  );
}

function Row({ b, reload }: { b: ReviewBot; reload: () => void }) {
  return (
    <StaffRow label={b.name} title={<><strong>{b.name}</strong> <span className="tag">{b.review?.label}</span>{b.status !== "active" && <span className="tag">{b.status_label}</span>}</>}
      meta={<>By {b.owner_name}, in {b.groups_count} {b.groups_count === 1 ? "group" : "groups"}. Sends to {b.webhook_host}. Added {formatAbsolute(b.created_at)}.</>}
      actions={<>
        <StaffAction label="Accept" name={`Accept ${b.name}`} title={`Mark ${b.name} as checked?`} confirm="Accept" effect={<p>Members see that Agora has checked it.</p>}
          run={async () => { await bots.review(b.id, "approved"); return "Marked as checked."; }} onDone={reload} />
        <StaffAction label="Refuse" name={`Refuse ${b.name}`} title={`Refuse ${b.name}?`} confirm="Refuse" danger effect={<p>It leaves the directory. The owner is told.</p>}
          fields={[{ name: "note", label: "Note for the owner", maxLength: 500 }]}
          run={async (v) => { await bots.review(b.id, "rejected", v.note); return "Refused."; }} onDone={reload} />
        {b.status === "suspended"
          ? <StaffAction label="Allow again" name={`Allow ${b.name} again`} title={`Allow ${b.name} again?`} confirm="Allow" effect={<p>The owner may turn it back on.</p>}
            run={async () => { await bots.unsuspend(b.id); return "The owner may turn it on."; }} onDone={reload} />
          : <StaffAction label="Stop" name={`Stop ${b.name}`} title={`Stop ${b.name} now?`} confirm="Stop it" danger reason
            effect={<p>It stops at once and leaves every group. The owner cannot turn it back on.</p>}
            run={async (v) => { await bots.suspend(b.id, v.reason!); return "Stopped."; }} onDone={reload} />}
      </>}>
      <p className="small flush">{b.description}</p>
      {b.commands.length > 0 && <p className="small muted flush">Commands: {b.commands.map((c) => `/${c}`).join(", ")}</p>}
    </StaffRow>
  );
}
