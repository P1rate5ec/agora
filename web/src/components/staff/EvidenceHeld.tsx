"use client";
// Staff (admins): copies kept before a deletion while a serious report was open. The list never shows content; opening a
// copy asks for a reason and is logged. A picture that was held is described, never shown.
import { useState } from "react";
import { staffSafety, type EvidenceItem, type EvidenceRecord, type EvidenceTrigger } from "@/lib/api/staffSafety";
import { Id, StaffAction, StaffPanel, StaffRow, StaffRows, useStaffList } from "./staffKit";
import { untilText } from "./FreezeAccount";

const WHY: Record<EvidenceTrigger, string> = {
  content_removed: "Removed by a moderator", account_erased: "The account was deleted", member_deleted: "The member deleted it",
  auto_hidden: "Hidden automatically",
  moderator: "Kept by a moderator", image_match: "Picture that matched known abuse material",
};
const STATE: Record<EvidenceItem["item_state"], string> = {
  kept: "", gone: "The content was already gone.", unreachable: "The content could not be read in time.", not_supported: "Only the report and account were kept.",
};

export function EvidenceHeld() {
  const state = useStaffList(() => staffSafety.evidence());
  const [open, setOpen] = useState<EvidenceRecord | null>(null);
  return (
    <StaffPanel title="Kept evidence" role="admin" state={state} isEmpty={(d) => d.length === 0} empty="No evidence is being kept."
      note="A small encrypted copy, kept before a deletion while a serious report was open. Each copy is deleted by itself on the date shown.">
      {(list) => (
        <StaffRows label="Kept evidence">
          {list.map((x) => (
            <StaffRow key={x.id} label={`Evidence ${x.id}`} title={<strong>{WHY[x.trigger] ?? "Kept"}</strong>}
              meta={<>Report <Id>{x.report_id}</Id> · member <Id>{x.user_id}</Id> · kept until {untilText(x.expires_at)}</>}
              actions={<>
                <StaffAction label="Open" name={`Open evidence ${x.id}`} title="Open this copy?" confirm="Open it" reason maxReason={500}
                  effect={<p>You will see what was reported and who the account belonged to. Opening it is logged with your name and reason.</p>}
                  fields={[{ name: "grant", label: "Approval id, when a second person must agree", maxLength: 64 }]}
                  run={async (v) => { setOpen(await staffSafety.readEvidence(x.id, v.reason!, v.grant || undefined)); return "Opened. This was logged."; }} />
                <StaffAction label="Keep longer" name={`Keep evidence ${x.id} longer`} title="Keep this copy longer?" confirm="Keep it" reason maxReason={500}
                  effect={<p>Only for a request from the police or a court. It can be kept for a year at most, and not made shorter again.</p>}
                  fields={[{ name: "days", label: "Days from today", type: "number", min: 1, max: 365, required: true }]}
                  run={async (v) => { const r = await staffSafety.extendEvidence(x.id, Number(v.days), v.reason!); state.reload(); return `Kept until ${untilText(r.expires_at)}.`; }} />
              </>}>
              {STATE[x.item_state] && <p className="small muted flush">{STATE[x.item_state]}</p>}
              {open?.id === x.id && <Copy copy={open} onHide={() => setOpen(null)} />}
            </StaffRow>
          ))}
        </StaffRows>
      )}
    </StaffPanel>
  );
}

function Copy({ copy, onHide }: { copy: EvidenceRecord; onHide: () => void }) {
  const { account, item, image, report } = copy.record;
  return (
    <div className="stack" role="group" aria-label="Kept copy">
      {(item.title || item.text) && <blockquote className="staff-row-text">{item.title && <strong>{item.title} </strong>}{item.text}</blockquote>}
      {image && <p className="small flush">A picture ({image.type}, {Math.max(1, Math.round(image.size / 1024))} KB) is held on the server. It is not shown here. Follow the incident procedure.</p>}
      <p className="small muted flush">{account ? `Account: ${account.name}${account.email ? `, ${account.email}` : ""}` : "No account details were kept."}</p>
      {report.details && <p className="small muted flush">Report: {report.details}</p>}
      <div className="row"><button type="button" className="btn btn-sm btn-ghost" onClick={onHide}>Hide</button></div>
    </div>
  );
}
