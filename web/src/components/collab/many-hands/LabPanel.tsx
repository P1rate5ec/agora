"use client";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { AskButton, ConfirmButton } from "@/components/Confirm";
import { Select } from "@/components/kit/Select";
import { Async } from "@/components/ui";
import { groups } from "@/lib/api/groups";
import { useApi } from "@/lib/useApi";
import { manyhands, type EthicsStatus, type Study } from "./api";
import { DataEntry } from "./DataEntry";
import { LabList } from "./Labs";
import { Results } from "./Results";
import { ETHICS_LABEL, message } from "./text";

function ethicsOptions(required: boolean) {
  const values: EthicsStatus[] = required ? ["pending", "approved"] : ["pending", "approved", "not_required"];
  return values.map((v) => ({ value: v, label: ETHICS_LABEL[v] }));
}

function EthicsFields({ required, status, onStatus, reference, onReference }: {
  required: boolean; status: EthicsStatus; onStatus: (s: EthicsStatus) => void; reference: string; onReference: (v: string) => void;
}) {
  return (
    <>
      <div className="field"><label htmlFor="mh-ethics">Your lab&apos;s ethics approval</label>
        <Select id="mh-ethics" value={status} options={ethicsOptions(required)} onChange={(v) => onStatus(v as EthicsStatus)} />
        {required && <span className="hint">You can sign now and confirm later, but data can only be sent once confirmed.</span>}</div>
      {status === "approved" && (
        <div className="field"><label htmlFor="mh-ref">Approval or exemption reference</label>
          <input id="mh-ref" value={reference} maxLength={200} onChange={(e) => onReference(e.target.value)} /></div>
      )}
    </>
  );
}

/** Sign the terms for one of your groups. `takeOver`: the same lab needs a new signer, or signs again. */
function JoinForm({ study, takeOver, onDone }: { study: Study; takeOver?: { group_id: string; lab_name: string }; onDone: () => void }) {
  const mine = useApi(() => groups.mine(), []);
  const [groupId, setGroupId] = useState(takeOver?.group_id ?? "");
  const [name, setName] = useState("");
  const [agreed, setAgreed] = useState(false);
  const [status, setStatus] = useState<EthicsStatus>("pending");
  const [reference, setReference] = useState("");
  const [error, setError] = useState<string | null>(null);
  const labs = (mine.data ?? []).filter((g) => g.kind !== "discuss");

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!groupId) return setError("Choose the group that is your lab.");
    if (name.trim().length < 2) return setError("Sign with your name.");
    if (!agreed) return setError("Tick that you read and accept the terms.");
    setError(null);
    try {
      await manyhands.join(study.id, { group_id: groupId, terms_hash: study.terms_hash ?? "", signed_name: name.trim(), ethics: { status, reference } });
      onDone();
    } catch (x) { setError(message(x)); }
  }
  if (!takeOver && !mine.loading && !mine.error && !labs.length) {
    return <p className="notice">A lab signs up as a group. <Link href="/groups">Make or join your lab&apos;s group</Link>, then come back.</p>;
  }
  return (
    <form className="card stack" onSubmit={submit} aria-label="Sign up your lab" noValidate>
      <h2 className="gh">{takeOver ? `Sign for ${takeOver.lab_name}` : "Sign up your lab"}</h2>
      {!takeOver && (
        <div className="field"><label htmlFor="mh-lab">Your lab (one of your groups)</label>
          <Select id="mh-lab" value={groupId} onChange={setGroupId} options={[{ value: "", label: "Choose…" }, ...labs.map((g) => ({ value: g.id, label: g.name }))]} />
          {mine.error && <span className="hint" role="alert">Could not load your groups. <button type="button" className="btn btn-sm" onClick={mine.reload}>Try again</button></span>}
        </div>
      )}
      <EthicsFields required={study.ethics_required} status={status} onStatus={setStatus} reference={reference} onReference={setReference} />
      <div className="field"><label htmlFor="mh-sign">Sign with your name</label>
        <input id="mh-sign" value={name} maxLength={200} autoComplete="name" onChange={(e) => setName(e.target.value)} />
        <span className="hint">You will be your lab&apos;s author, and the only one who sends its data.</span></div>
      <label className="check"><input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} /> I read the terms above and accept them for my lab</label>
      {error && <p className="alert" role="alert">{error}</p>}
      <div className="row"><button type="submit" className="btn btn-primary">Sign the terms</button></div>
    </form>
  );
}

function Sealed({ study }: { study: Study }) {
  const sub = useApi(() => manyhands.submission(study.id), [study.id]);
  return (
    <Async state={sub} skeleton="row">
      {(s) => (
        <div className="card stack">
          <p><strong>Your lab&apos;s data is sealed{s.late ? ", marked late" : ""}.</strong> {s.rows ? `${s.rows.length} row${s.rows.length === 1 ? "" : "s"}.` : "Only the signer can read the rows before release."}</p>
          {s.late && <p className="small">It returned after the deadline, so the lab is thanked rather than listed as an author.</p>}
          <p className="small muted" style={{ overflowWrap: "anywhere" }}>Fingerprint: {s.sha256}{s.seal_id ? "" : " (no independent timestamp yet)"}</p>
        </div>
      )}
    </Async>
  );
}

function Ethics({ study, reload }: { study: Study; reload: () => void }) {
  const [status, setStatus] = useState<EthicsStatus>(study.you.ethics_status ?? "pending");
  const [reference, setReference] = useState(study.you.ethics_ref ?? "");
  const [error, setError] = useState<string | null>(null);
  return (
    <form className="card stack" aria-label="Ethics confirmation" onSubmit={async (e) => {
      e.preventDefault();
      setError(null);
      try { await manyhands.ethics(study.id, status, reference); reload(); } catch (x) { setError(message(x)); }
    }}>
      <EthicsFields required={study.ethics_required} status={status} onStatus={setStatus} reference={reference} onReference={setReference} />
      {error && <p className="alert" role="alert">{error}</p>}
      <div className="row"><button type="submit" className="btn">Save confirmation</button></div>
    </form>
  );
}

/** What a lab, an invited person or a visitor can do. */
export function LabPanel({ study, reload }: { study: Study; reload: () => void }) {
  const you = study.you;
  const [error, setError] = useState<string | null>(null);
  const labs = useApi(() => (you.role === "lab" ? manyhands.labs(study.id) : Promise.resolve([])), [study.id, you.role, you.status]);
  const open = study.status === "recruiting" && !study.past_deadline;
  const running = study.status === "recruiting" || study.status === "closed";

  if (you.role !== "lab") {
    if (!open) return <p className="notice">This study is not taking new labs.</p>;
    if (study.labs_signed >= study.target_labs) return <p className="notice">All lab places are taken.</p>;
    return (
      <div className="stack">
        <JoinForm study={study} onDone={reload} />
        {you.role === "invited" && (
          <div className="row">
            <ConfirmButton label="Decline the invitation" question="Decline this invitation?" yesLabel="Decline"
              onConfirm={async () => { try { await manyhands.decline(study.id); reload(); } catch (e) { setError(message(e)); } }} />
          </div>
        )}
        {error && <p className="alert" role="alert">{error}</p>}
      </div>
    );
  }
  const takeOver = { group_id: you.group_id!, lab_name: you.lab_name! };
  return (
    <section className="stack" aria-label="Your lab">
      {running && you.status === "accepted" && you.needs_signer && (
        <><p className="alert" role="alert">The person who signed for {you.lab_name} left the group. Someone else has to sign.</p>
          <JoinForm study={study} takeOver={takeOver} onDone={reload} /></>
      )}
      {running && you.status === "dropped" && (
        <><p className="notice">{you.lab_name} withdrew from this study.</p>{open && <JoinForm study={study} takeOver={takeOver} onDone={reload} />}</>
      )}
      {you.status === "submitted" && <Sealed study={study} />}
      {running && you.status === "accepted" && you.signer && (
        <>
          {(study.ethics_required || you.ethics_status !== "pending") && <Ethics study={study} reload={reload} />}
          {study.ethics_required && you.ethics_status !== "approved"
            ? <p className="notice">Confirm your ethics approval above to unlock data entry.</p>
            : <DataEntry study={study} onSubmitted={reload} />}
        </>
      )}
      {running && you.status === "accepted" && !you.signer && !you.needs_signer && <p className="notice">A colleague signed for {you.lab_name} and sends its data.</p>}
      {study.status === "released" && (you.in_results ? <Results study={study} />
        : <p className="notice">The results are shared with the labs whose data is in them.</p>)}
      {running && you.can_withdraw && (
        <div className="row">
          <AskButton label="Withdraw our lab" prompt="Why? Only the proposer sees this." submitLabel="Withdraw" danger
            onSubmit={async (why) => { setError(null); try { await manyhands.dropout(study.id, why); reload(); } catch (e) { setError(message(e)); } }} />
        </div>
      )}
      {error && <p className="alert" role="alert">{error}</p>}
      <h2 className="gh">Labs</h2>
      <Async state={labs} skeleton="row">{(list) => <LabList labs={list} ethics={study.ethics_required} />}</Async>
    </section>
  );
}
