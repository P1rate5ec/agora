"use client";
import { useState } from "react";
import type { Escalation } from "@/lib/api/secondopinion";
import { BottomSheet } from "@/components/kit";
import { WhenEnabled } from "@/components/WhenEnabled";
import { AskForm, Sent, type AskContext } from "./secondopinion/AskForm";

/** Reusable "Get a second opinion" button + dialog. Shows nothing while the feature is switched off. */
export function SecondOpinionButton(context: AskContext) {
  return <WhenEnabled module="secondopinion"><Button {...context} /></WhenEnabled>;
}

function Button(context: AskContext) {
  const [open, setOpen] = useState(false);
  const [sent, setSent] = useState<Escalation | null>(null);
  return (
    <>
      <button type="button" className="btn btn-sm" onClick={() => { setSent(null); setOpen(true); }}>Get a second opinion</button>
      <BottomSheet open={open} onClose={() => setOpen(false)} title="Get a second opinion">
        {sent ? <Sent esc={sent} /> : <AskForm context={context} onSent={setSent} onCancel={() => setOpen(false)} />}
      </BottomSheet>
    </>
  );
}
