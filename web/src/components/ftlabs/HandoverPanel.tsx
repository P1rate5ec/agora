"use client";
import Link from "next/link";
import { useId, useState } from "react";
import { ftlabs, type Engagement, type LabOptions } from "@/lib/api/ftlabs";
import { sha256Hex } from "@/lib/browserCrypto";
import { formatDay } from "@/lib/format";
import { ConfirmButton } from "@/components/Confirm";
import { CardTitle } from "@/components/kit";
import { percent } from "./labels";
import { Files } from "./TrainingPanel";
import { ActError, useAct } from "./useAct";
import s from "./ftlabs.module.css";

/** The accepted model: download it, check it is the right one, record the hand-over, clean up. */
export function HandoverPanel({ e, options, reload }: { e: Engagement; options: LabOptions; reload: () => void }) {
  const id = useId();
  const act = useAct(reload);
  const [match, setMatch] = useState<"" | "same" | "other">("");
  const [note, setNote] = useState("");
  const a = e.accepted;
  if (!a) return null;
  const j = e.jobs.find((x) => x.id === a.job_id);
  const h = e.handover.at(-1);
  const can = e.you_can;
  return (
    <section className="card stack" aria-label="Hand-over">
      <CardTitle as="h2">Hand-over</CardTitle>
      <p className="flush">{a.by} accepted the model on {formatDay(a.at)}{a.mode === "manual" ? " after the group's own check" : ""}.</p>
      {a.note && <p className={`small ${s.text}`}>&ldquo;{a.note}&rdquo;</p>}
      {j && <Files e={e} j={j} act={act} />}
      {e.files_removed_at && <p className="small muted flush">Agora&rsquo;s copy was removed on {formatDay(e.files_removed_at)}.</p>}
      <details className={s.more}><summary>Fingerprint of the model file</summary><p className="flush"><code className={s.code}>{a.weights_sha256}</code></p></details>
      {can.hand_over && (
        <>
          <div className="field">
            <label htmlFor={`${id}-f`}>Check the file you received (optional)</label>
            <input id={`${id}-f`} type="file" accept=".safetensors" aria-describedby={`${id}-fh`} onChange={(x) => {
              const f = x.target.files?.[0];
              setMatch("");
              if (f) void act.run(async () => setMatch((await sha256Hex(f)) === a.weights_sha256 ? "same" : "other"));
            }} />
            <p id={`${id}-fh`} className="hint">Compared on this device. The file is not sent anywhere.</p>
          </div>
          {match === "same" && <p role="status" className="flush">This is the accepted model.</p>}
          {match === "other" && <p role="alert" className="alert alert-error">This is not the accepted model. Download it again.</p>}
          <div className="field"><label htmlFor={`${id}-n`}>Note (optional)</label><input id={`${id}-n`} type="text" maxLength={2000} value={note} onChange={(x) => setNote(x.target.value)} /></div>
          <div><ConfirmButton danger={false} className="btn-primary" label="We have the model" yesLabel="Record it" disabled={match === "other" || act.busy} question="Record that your group received the model?"
            onConfirm={async () => { await act.run(() => ftlabs.handOver(e.id, { weights_sha256: match === "same" ? a.weights_sha256 : "", note: note.trim() }), "Hand-over recorded"); }} /></div>
        </>
      )}
      {h && (
        <>
          <dl className="kv">
            <div><dt>Handed over</dt><dd>{formatDay(h.at)}, recorded by {h.recorded_by}</dd></div>
            <div><dt>Owned by</dt><dd>{h.owners.map((o) => (h.owners.length > 1 ? `${o.name} (${percent(o.share_bps / 10000)})` : o.name)).join(", ")}</dd></div>
            <div><dt>Ownership record</dt><dd>{h.registration === "registered" ? <Link href="/ip-registry">Registered</Link> : h.registration === "failed" ? "Could not be made yet" : "Not made"}</dd></div>
            {h.note && <div><dt>Note</dt><dd className={s.text}>{h.note}</dd></div>}
          </dl>
          {can.register && h.registration !== "registered" && options.ownership_available && <div><button type="button" className="btn btn-sm" disabled={act.busy} onClick={() => void act.run(() => ftlabs.register(e.id), "Ownership recorded")}>Make the ownership record</button></div>}
          {can.remove_files && <div><ConfirmButton label="Remove Agora's copy" yesLabel="Remove" question="Remove the data files and the model from Agora's computers? Download the model first."
            onConfirm={async () => { await act.run(() => ftlabs.removeFiles(e.id), "Files removed"); }} /></div>}
        </>
      )}
      <ActError act={act} />
    </section>
  );
}
