"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { ConfirmButton } from "@/components/Confirm";
import { BottomSheet } from "@/components/kit/BottomSheet";
import { ErrorLine, FilePick, Next, SealedAt, State, Technical, fileName, fromBase64, useAct, type HashedFile } from "@/components/evidence/parts";
import { PeoplePicker } from "@/components/evidence/PeoplePicker";
import s from "@/components/evidence/evidence.module.css";
import { seals, type SealView } from "@/lib/api/seals";
import { download } from "@/lib/browserCrypto";
import { checkProof, type ProofFile } from "@/lib/evidence/proof";
import { formatDay } from "@/lib/format";
import { invalidate } from "@/lib/queryCache";
import { useApi } from "@/lib/useApi";
import { ProofChecks } from "./CheckProof";
import { SealState } from "./SealList";
import { nextText, ruleText, stampText } from "./words";
import { ReportContent } from "@/components/ReportContent";

function CompareSheet({ x, open, onClose }: { x: SealView; open: boolean; onClose: () => void }) {
  const [file, setFile] = useState<HashedFile | null>(null);
  const proof = useApi(async (): Promise<{ proof: ProofFile; keys: string[] } | null> => {
    if (!open) return null;
    const [p, k] = await Promise.all([seals.proof(x.seal_id), seals.keys()]);
    return { proof: p, keys: k.keys.map((y) => y.public_key) };
  }, [open, x.seal_id]);
  return (
    <BottomSheet open={open} onClose={() => { setFile(null); onClose(); }} title="Check a file against this seal" width={560}>
      <div className="stack">
        <FilePick label="File" value={file} onChange={setFile} hint="Compared here in your browser. Nothing is uploaded." />
        {proof.error && <ErrorLine text={`The proof could not be loaded: ${proof.error}`} />}
        {file && proof.data && <ProofChecks result={checkProof(proof.data.proof, file.sha256, proof.data.keys)} />}
      </div>
    </BottomSheet>
  );
}

function Approvers({ x, onChange }: { x: SealView; onChange: (x: SealView) => void }) {
  const [replacing, setReplacing] = useState<string | null>(null);
  const { busy, error, run } = useAct();
  if (!x.approvers.length) return null;
  return (
    <section className="card stack" aria-label="Approvals">
      <h2 className="flush">Approvals</h2>
      <ul className={s.people}>
        {x.approvers.map((p) => (
          <li key={p.user_id} className={s.person}><span>{p.name}</span>
            {p.approved_at ? <State tone="ok" k="done">Approved {formatDay(p.approved_at)}</State> : p.gone ? <State tone="bad" k="caution">Left Agora</State> : <State tone="quiet" k="wait">Not yet</State>}
            {x.is_owner && !x.released && p.gone && !p.approved_at && <button type="button" className="btn btn-sm" onClick={() => setReplacing(p.user_id)}>Replace</button>}
          </li>
        ))}
      </ul>
      {replacing && <PeoplePicker label="Choose the new person" value={[]} exclude={x.approvers.map((p) => p.user_id)} hint="They are asked right away. Approvals already given stay."
        onChange={(v) => { if (v[0]) void run(async () => { onChange(await seals.replaceApprover(x.seal_id, replacing, v[0]!.user_id)); setReplacing(null); }, "Replaced"); }} />}
      {busy && <p className="small muted" role="status">Saving…</p>}
      <ErrorLine text={error} />
    </section>
  );
}

export function SealDetail({ x, onChange }: { x: SealView; onChange: (x: SealView) => void }) {
  const router = useRouter();
  const [compare, setCompare] = useState(false);
  const { busy, error, run } = useAct();
  const change = (fn: () => Promise<SealView>, done: string) => run(async () => { onChange(await fn()); invalidate(["seals"]); }, done);
  const next = nextText(x);
  const saveProof = () => run(async () => download(new Blob([JSON.stringify(await seals.proof(x.seal_id), null, 2)], { type: "application/json" }), fileName(x.title, "-proof.json")));
  const open = () => run(async () => {
    const p = await seals.payload(x.seal_id);
    download(new Blob([fromBase64(p.payload_b64)]), p.filename || fileName(x.title, ".bin"));
  });
  const blinded = x.commit_alg !== "sha256";
  return (
    <div className="stack">
      <section className="card stack" aria-label="This seal">
        <SealState x={x} />
        {next && <Next>{next}</Next>}
        <dl className="kv">
          <div><dt>Sealed</dt><dd><SealedAt at={x.timestamp.at} />{!x.is_owner && ` by ${x.owner_name}`}</dd></div>
          <div><dt>Time from</dt><dd>{stampText(x)}</dd></div>
          <div><dt>Opening</dt><dd>{x.released && x.released_at ? `Opened ${formatDay(x.released_at)}` : ruleText(x)}</dd></div>
          {x.is_owner && <div><dt>Content</dt><dd>{x.has_ciphertext ? "Agora keeps an encrypted copy (Agora holds the key)" : "Only you have it"}</dd></div>}
          {x.is_owner && blinded && !x.has_ciphertext && <div><dt>Secret code</dt><dd>{x.code_kept ? "Kept by Agora and added to your proof file" : "Only in the proof file you saved when sealing"}</dd></div>}
          {x.meta.note && <div><dt>Note</dt><dd className={s.text}>{x.meta.note}</dd></div>}
        </dl>
        <ErrorLine text={error} />
        <div className={s.actions}>
          {x.can_approve && <ConfirmButton label="Approve opening" danger={false} className="" yesLabel="Approve" disabled={busy}
            question="Approve? You can take this back until it opens." onConfirm={() => void change(() => seals.approve(x.seal_id), "Approved")} />}
          {x.my_approval && !x.released && <button type="button" className="btn" disabled={busy} onClick={() => void change(() => seals.takeBack(x.seal_id), "Approval taken back")}>Take my approval back</button>}
          {x.is_owner && x.release_policy?.type === "inactivity" && !x.released && <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void change(() => seals.checkIn(x.seal_id), "Checked in")}>I am here: check in</button>}
          {x.can_open && <button type="button" className={x.is_owner ? "btn" : "btn btn-primary"} disabled={busy} onClick={() => void open()}>Download the content</button>}
          {x.sha256 && <><button type="button" className="btn" disabled={busy} onClick={() => void saveProof()}>Download the proof</button>
          <button type="button" className="btn" onClick={() => setCompare(true)}>Check a file</button></>}
        </div>
        {x.is_owner && !x.code_kept && blinded && !x.has_ciphertext && <p className="small muted flush">This copy of the proof has no secret code in it. Use the file you saved when sealing.</p>}
        <Technical rows={[["Sealed value (SHA-256)", x.sha256], ["Seal number", x.seal_id]]} />
        <div><ReportContent surface="seal:seal" id={x.seal_id} what="this seal" mine={x.is_owner} /></div>
      </section>
      <Approvers x={x} onChange={onChange} />
      {x.is_owner && x.origin === "member" && (
        <section className="card stack" aria-label="Erase">
          <h2 className="flush">Erase this seal</h2>
          <p className="small muted flush">The name, note, rule, code and any stored content go for good. The bare sealed value stays in Agora&rsquo;s log, because later seals build on it. A proof file you downloaded still works.</p>
          <div><ConfirmButton label="Erase" yesLabel="Erase for good" question="Erase it? This cannot be undone." disabled={busy}
            onConfirm={async () => { if (await run(() => seals.erase(x.seal_id), "Erased")) { invalidate(["seals"]); router.push("/seals"); } }} /></div>
        </section>
      )}
      <CompareSheet x={x} open={compare} onClose={() => setCompare(false)} />
    </div>
  );
}
