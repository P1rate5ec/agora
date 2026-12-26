"use client";
import { StatusTag } from "@/components/ui";
import type { LabRow } from "./api";
import { ETHICS_LABEL, LAB_LABEL } from "./text";

export function LabList({ labs, ethics }: { labs: LabRow[]; ethics: boolean }) {
  if (!labs.length) return <p className="notice">No lab has signed yet.</p>;
  return (
    <ul className="stack" style={{ listStyle: "none", padding: 0 }} aria-label="Labs">
      {labs.map((l) => (
        <li key={l.lab_id} className="card spread">
          <span>
            <strong>{l.lab_name}</strong> <span className="small muted">signed by {l.signer_name}</span>
            {ethics && <span className="small muted"> · ethics: {ETHICS_LABEL[l.ethics_status].toLowerCase()}{l.ethics_ref ? ` (${l.ethics_ref})` : ""}</span>}
            {l.dropped_reason && <span className="small muted"> · reason: {l.dropped_reason}</span>}
            {l.needs_signer && <span className="tag tag-accent">needs a new signer</span>}
          </span>
          <StatusTag status={l.status} label={LAB_LABEL[l.status]} />
        </li>
      ))}
    </ul>
  );
}
