"use client";
// What the team does: seal the prediction, choose a lab, write the protocol, pay into escrow, open the prediction.
import Link from "next/link";
import { useState } from "react";
import { blindValidation, type Custody, type Study } from "@/lib/api/blindvalidation";
import { keyFile, pack, readKeyFile, savedKeys, saveKey, sealForTeam, type Package } from "@/lib/blindvalidation/seal";
import type { FundOut } from "@/lib/api/escrow";
import { b64e } from "@/lib/vault/crypto";
import { download } from "@/lib/browserCrypto";
import { useApi } from "@/lib/useApi";
import { ConfirmButton } from "@/components/Confirm";
import { Check, Choice, ErrorLine, messageOf, PeoplePicker, SendForm, useAct } from "@/components/trust/parts";
import css from "@/components/trust/trust.module.css";
import { PackageFields } from "./PackageParts";
import { priceText } from "./words";

type Props = { study: Study; onChange: (s: Study) => void };
const EMPTY: Package = { text: "", file: null };
const saveBackup = (s: Study, key: string) => download(keyFile(s, key), `agora-prediction-key-${s.id.slice(0, 8)}.json`);

export function SealPrediction({ study, onChange }: Props) {
  const [p, setP] = useState(EMPTY);
  const [custody, setCustody] = useState<Custody>("agora");
  const [kept, setKept] = useState(false);
  async function send() {
    const plain = pack(p);
    if (custody === "agora") return onChange(await blindValidation.sealPrediction(study.id, { payload_b64: b64e(plain), custody }));
    const { body, openingKey } = await sealForTeam(plain);
    // The key is safe on this device and in the member's downloads before the sealed prediction leaves the browser.
    saveBackup(study, openingKey);
    await saveKey(study.id, openingKey).catch(() => undefined);
    onChange(await blindValidation.sealPrediction(study.id, body));
  }
  return (
    <SendForm label="Seal the prediction" submit="Seal the prediction" busyLabel="Sealing…" done="Your prediction is sealed" onSend={send}>
      <PackageFields label="Your prediction" value={p} onChange={setP}
        hint="Say what you expect and what would prove you wrong, with numbers where you can. Nobody can change it after a lab is invited." />
      <fieldset className={css.form} style={{ border: 0, padding: 0, margin: 0 }}>
        <legend style={{ marginBottom: 8, padding: 0 }}>Who can open it</legend>
        <Choice name="custody" checked={custody === "agora"} onPick={() => setCustody("agora")} title="Agora opens it for you">
          It opens by itself together with the result. It is stored encrypted, but Agora holds the key.</Choice>
        <Choice name="custody" checked={custody === "team"} onPick={() => setCustody("team")} title="Only you can open it">
          It is encrypted in this browser and Agora never gets the key. You open it yourself when the result is in. If you lose the key, the record says that the prediction was withheld.</Choice>
      </fieldset>
      {custody === "team" && <Check checked={kept} onChange={setKept}>A key file downloads when I seal. I will keep it safe, because nobody can replace it.</Check>}
    </SendForm>
  );
}

export function InviteLab({ study, onChange }: Props) {
  const act = useAct();
  const [who, setWho] = useState<{ user_id: string; display_name: string } | null>(null);
  return (
    <>
      <p>The lab reads the title and the field of your study, never the prediction. Check that the title does not give away what you expect.</p>
      <PeoplePicker keyName={study.id} search={(q) => blindValidation.labCandidates(study.id, q)} searchLabel="Find somebody to run the study" pickLabel="Choose" picked={who?.user_id ?? null}
        busy={act.busy} onPick={setWho} leftOut="Some people are not listed because they are not independent: you are connected, share a group or wrote a paper together." />
      {who && <div style={{ marginTop: 12 }}><ConfirmButton key={who.user_id} label={`Invite ${who.display_name}`} question={`Invite ${who.display_name}? After this the prediction can no longer be replaced.`}
        yesLabel="Send invitation" danger={false} className="btn-primary" onConfirm={async () => { await act.run(async () => onChange(await blindValidation.inviteLab(study.id, who.user_id)), "Invitation sent"); }} /></div>}
      <ErrorLine error={act.error} />
    </>
  );
}

export function SendProtocol({ study, onChange }: Props) {
  const [p, setP] = useState(EMPTY);
  return (
    <SendForm label="Send the protocol" submit={study.protocol_version ? "Send the new protocol" : "Send the protocol"} done="The protocol is with the lab"
      onSend={async () => onChange(await blindValidation.sendProtocol(study.id, b64e(pack(p))))}>
      <PackageFields label="Protocol" value={p} onChange={setP}
        hint="What to measure, how many samples, which ones do not count, and what to report. Do not write what you expect to see: the lab reads this." />
    </SendForm>
  );
}

/** Signing starts the payment; the money itself is paid on the card partner's page, so its link must stay on screen. */
export function FundStudy({ study, onDone }: { study: Study; onDone: () => void }) {
  const act = useAct();
  const [started, setStarted] = useState<FundOut | null>(null);
  return (
    <>
      <p>{study.payment_rule}</p>
      <p>The price is {priceText(study)}. It stays in escrow until the lab sends its result, and goes back to you if the study ends without one.</p>
      {started && <p role="status">{started.checkout_url ? "You signed. Now pay on the page of the card partner. The lab can start as soon as the partner confirms the payment."
        : "You signed and the payment has started. The lab can start as soon as the card partner confirms it."}</p>}
      <div className="row">
        {started ? <>
          {started.checkout_url && <a className="btn btn-primary" href={started.checkout_url} target="_blank" rel="noopener noreferrer">Open the payment page</a>}
          <button type="button" className="btn" onClick={onDone}>Check the payment</button>
        </> : <ConfirmButton label="Sign and pay into escrow" question={`Pay ${priceText(study)} into escrow?`} yesLabel="Sign and pay" danger={false} className="btn-primary"
          onConfirm={async () => { await act.run(async () => setStarted(await blindValidation.fund(study.id))); }} />}
        {study.deal_id && <Link className="btn" href={`/escrow/${encodeURIComponent(study.deal_id)}`}>See the agreement</Link>}
      </div>
      <ErrorLine error={act.error} />
    </>
  );
}

/** Team custody: the saved key opens it in one press; the backup file works on another device. */
export function OpenPrediction({ study, onChange }: Props) {
  const act = useAct();
  const keys = useApi(() => savedKeys(study.id), [study.id]);
  const [fileErr, setFileErr] = useState<string | null>(null);
  const has = !!keys.data?.length;
  const tryKeys = (list: string[]) => act.run(async () => {
    let last: unknown = new Error("No key found");
    for (const k of list) {
      try { return onChange(await blindValidation.openPrediction(study.id, k)); } catch (e) {
        last = e;
        if ((e as { status?: number }).status !== 400) break;  // only "wrong key" is worth trying the next one
      }
    }
    throw last;
  }, "The prediction is open");
  async function fromFile(f: File | undefined) {
    setFileErr(null);
    if (!f) return;
    try { await tryKeys([readKeyFile(await f.text(), study.id)]); } catch (e) { setFileErr(messageOf(e)); }
  }
  return (
    <>
      <p>{study.state === "opened" ? "The record says that the prediction was withheld. You can still open it, and the record will say that it was opened late."
        : "You see the result as soon as you open your prediction. If you do not open it in time, the result is shown without it and the record says so."}</p>
      {has && <p><button type="button" className="btn btn-primary" disabled={act.busy} onClick={() => void tryKeys(keys.data!)}>{act.busy ? "Opening…" : "Open the prediction"}</button></p>}
      {keys.data && !has && <p>The key is not on this device. Use the key file you downloaded when you sealed the prediction.</p>}
      <div className="field">
        <label htmlFor="bv-key">{has ? "Or use the key file" : "Key file"}</label>
        <input id="bv-key" type="file" accept="application/json,.json" onChange={(e) => void fromFile(e.target.files?.[0])} />
      </div>
      <ErrorLine error={act.error ?? fileErr} />
    </>
  );
}

/** While the study runs: get the backup of the opening key again. */
export function KeyBackup({ study }: { study: Study }) {
  const keys = useApi(() => savedKeys(study.id), [study.id]);
  if (!keys.data) return null;
  return keys.data.length
    ? <p className="row"><button type="button" className="btn btn-sm" onClick={() => saveBackup(study, keys.data![0]!)}>Download the key file again</button></p>
    : <p className="muted small">The key to your prediction is not on this device. Keep the key file you downloaded: you need it when the result is in.</p>;
}
