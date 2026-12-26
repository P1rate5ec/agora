"use client";
// What the lab does: answer the invitation, agree to the protocol, send the result.
import { useState } from "react";
import { blindValidation, type Study } from "@/lib/api/blindvalidation";
import { hashB64, pack, type Package } from "@/lib/blindvalidation/seal";
import { b64e } from "@/lib/vault/crypto";
import { useApi } from "@/lib/useApi";
import { ConfirmButton } from "@/components/Confirm";
import { Async } from "@/components/ui";
import { Check, ErrorLine, SendForm, TextField, useAct } from "@/components/trust/parts";
import { PackageFields, PackageView } from "./PackageParts";
import { priceText } from "./words";

type Props = { study: Study; onChange: (s: Study) => void; onLeft: () => void };

export function AnswerInvitation({ study, onChange, onLeft }: Props) {
  const [free, setFree] = useState(false);
  const [open, setOpen] = useState(false);
  const act = useAct();
  return (
    <>
      <p>You run an experiment without knowing what {study.team_name ?? "the team"} predicts. You agree on the protocol together before you start.</p>
      <p><strong>{priceText(study)}.</strong> {study.payment_rule}</p>
      <SendForm label="Answer the invitation" submit="Accept the study" done="You accepted the study" onSend={async () => onChange(await blindValidation.accept(study.id))}>
        <Check checked={free} onChange={setFree}>I have no stake in the outcome and no tie to the team.</Check>
        <Check checked={open} onChange={setOpen}>I agree that the outcome is published with both names, whatever it is.</Check>
      </SendForm>
      <div style={{ marginTop: 12 }}><ConfirmButton label="Decline" question="Decline this study? You cannot be asked for it again." yesLabel="Decline"
        onConfirm={async () => { if (await act.run(() => blindValidation.decline(study.id), "You declined the study")) onLeft(); }} /></div>
      <ErrorLine error={act.error} />
    </>
  );
}

/** The lab agrees to exactly the text on screen: its hash is worked out here and must be the one the study names. */
export function AnswerProtocol({ study, onChange }: Omit<Props, "onLeft">) {
  const act = useAct();
  const [asking, setAsking] = useState(false);
  const [note, setNote] = useState("");
  const state = useApi(async () => {
    const { protocol_b64 } = await blindValidation.protocol(study.id);
    return { b64: protocol_b64, sha: await hashB64(protocol_b64) };
  }, [study.id, study.protocol_version]);
  return (
    <Async state={state} skeleton="card" skeletonCount={1}>
      {({ b64, sha }) => (
        <div className="stack">
          <PackageView b64={b64} title="Protocol" empty="The protocol is no longer available." />
          <p>After you agree, neither side can change it. Ask for a change if something is missing or cannot be done.</p>
          <div className="row">
            <ConfirmButton label="Agree to the protocol" question="Agree to this protocol as it is?" yesLabel="Agree" danger={false} className="btn-primary"
              onConfirm={async () => { await act.run(async () => onChange(await blindValidation.agreeProtocol(study.id, sha, study.result_deadline)), "You agreed to the protocol"); }} />
            {!asking && <button type="button" className="btn" onClick={() => setAsking(true)}>Ask for a change</button>}
          </div>
          {asking && <SendForm label="Ask for a change" submit="Send the request" done="Your request is with the team" onSend={async () => onChange(await blindValidation.requestChanges(study.id, note))}>
            <TextField label="What should change?" value={note} onChange={setNote} rows={4} max={2000} hint="The team reads this and sends you a new protocol." />
          </SendForm>}
          <ErrorLine error={act.error} />
        </div>)}
    </Async>
  );
}

export function SendResult({ study, onChange }: Omit<Props, "onLeft">) {
  const [p, setP] = useState<Package>({ text: "", file: null });
  const [followed, setFollowed] = useState(false);
  return (
    <SendForm label="Send the result" submit="Send the result" done="Your result is in"
      onSend={async () => onChange(await blindValidation.submitResult(study.id, b64e(pack(p)), study.protocol_sha256 ?? ""))}>
      <PackageFields label="Result" value={p} onChange={setP} hint="Report what the protocol asks for, and anything that did not go to plan. You cannot change it after you send it." />
      <Check checked={followed} onChange={setFollowed}>This result follows the agreed protocol.</Check>
    </SendForm>
  );
}
