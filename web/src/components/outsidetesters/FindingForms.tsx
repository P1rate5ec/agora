"use client";
// Forms around one finding: write it (tester), answer it (owner), ask the arbiter (tester), decide (arbiter).
import { useId, useState } from "react";
import { outsideTesters, type Finding, type Programme, type Severity } from "@/lib/api/outsidetesters";
import { asEvidence, attachable, loadAsked } from "@/lib/outsidetesters";
import { SegmentedControl, Select } from "@/components/kit";
import { SendForm, TextField } from "@/components/trust/parts";
import css from "@/components/trust/trust.module.css";
import { SEVERITIES, SEVERITY, severityOptions } from "./words";

const MAX_EVIDENCE = 5;

function SeverityField({ label, value, onChange, from = "low", hint }: { label: string; value: Severity; onChange: (s: Severity) => void; from?: Severity; hint?: string }) {
  const id = useId();
  return (
    <div className="field" style={{ maxWidth: 260 }}><label htmlFor={id}>{label}</label>
      <Select id={id} value={value} onChange={(v) => onChange(v as Severity)} options={severityOptions.filter((o) => SEVERITIES.indexOf(o.value) >= SEVERITIES.indexOf(from))} />
      {hint && <p className="hint">{hint}</p>}</div>
  );
}

export function WriteFinding({ programme: p, onSent }: { programme: Programme; onSent: () => void }) {
  const [asked] = useState(() => loadAsked(p.id).filter(attachable).reverse());
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [severity, setSeverity] = useState<Severity>("medium");
  const [picked, setPicked] = useState<string[]>([]);
  const toggle = (id: string) => setPicked((x) => (x.includes(id) ? x.filter((y) => y !== id) : [...x, id]));
  return (
    <SendForm label="Report a finding" submit="Send the finding" done="Your finding is with the owner"
      onSend={async () => { await outsideTesters.submitFinding(p.id, { title: title.trim(), body: body.trim(), severity, evidence: asked.filter((a) => picked.includes(a.probe_id)).map(asEvidence) }); onSent(); }}>
      <TextField label="Title" value={title} onChange={setTitle} max={200} hint="The title can become public before the details do. Keep the details out of it." />
      <TextField label="What goes wrong" value={body} onChange={setBody} rows={6} max={20000} hint="What you asked, what came back, what is right, and how to see it again." />
      <SeverityField label="How serious is it" value={severity} onChange={setSeverity} />
      {asked.length > 0 && (
        <fieldset style={{ border: 0, padding: 0, margin: 0 }}>
          <legend style={{ marginBottom: 8, padding: 0 }}>Attach answers from the room (up to {MAX_EVIDENCE})</legend>
          <div className="stack">{asked.map((a) => (
            <label key={a.probe_id} className={css.choice}>
              <input type="checkbox" checked={picked.includes(a.probe_id)} disabled={!picked.includes(a.probe_id) && picked.length >= MAX_EVIDENCE} onChange={() => toggle(a.probe_id)} />
              <span style={{ minWidth: 0, overflowWrap: "anywhere" }}><strong>{a.question.slice(0, 160)}</strong><span>{a.answer.slice(0, 160)}</span></span>
            </label>))}</div>
          <p className="muted small" style={{ marginTop: 8 }}>Agora confirms to the owner that the room gave exactly these answers.</p>
        </fieldset>)}
      <p className="muted small">The owner has {p.triage_days} days to answer. The title becomes public after {p.disclosure_days} days unless the finding is turned down. Do not share the details before then.</p>
    </SendForm>
  );
}

export function TriageForm({ programmeId, finding: f, others, onDone }: { programmeId: string; finding: Finding; others: Finding[]; onDone: () => void }) {
  const id = useId();
  const earlier = others.filter((o) => o.id !== f.id && o.submitted_at <= f.submitted_at);
  const suggested = earlier.find((o) => o.id === f.suggested_duplicate_of);
  const [decision, setDecision] = useState<"accept" | "reject" | "duplicate">("accept");
  const [severity, setSeverity] = useState<Severity>(f.severity_claimed);
  const [first, setFirst] = useState(suggested?.id ?? earlier[0]?.id ?? "");
  const [note, setNote] = useState("");
  const lower = decision === "accept" && SEVERITIES.indexOf(severity) < SEVERITIES.indexOf(f.severity_claimed);
  return (
    <SendForm label="Answer this finding" submit="Send the answer" done="The tester has your answer" onSend={async () => {
      await outsideTesters.triage(programmeId, f.id, { decision, note: note.trim(), ...(decision === "accept" ? { severity } : {}), ...(decision === "duplicate" ? { duplicate_of: first } : {}) });
      onDone();
    }}>
      {suggested && <p className="notice" role="note">This looks like “{suggested.title}”. Only you see this hint. Compare the two yourself.</p>}
      <SegmentedControl label="Your answer" value={decision} onChange={(v) => setDecision(v as typeof decision)}
        options={[{ value: "accept", label: "Accept" }, { value: "reject", label: "Turn down" }, ...(earlier.length ? [{ value: "duplicate", label: "Duplicate" }] : [])]} />
      {decision === "accept" && <SeverityField label="How serious is it" value={severity} onChange={setSeverity} hint={`The tester says ${SEVERITY[f.severity_claimed].toLowerCase()}.`} />}
      {decision === "duplicate" && <div className="field"><label htmlFor={`${id}-d`}>Which finding was first</label><Select id={`${id}-d`} value={first} onChange={setFirst} options={earlier.map((o) => ({ value: o.id, label: o.title }))} /></div>}
      <TextField label={decision === "accept" ? "Note to the tester" : "Your reason"} value={note} onChange={setNote} rows={3} max={4000} required={decision === "reject" || lower}
        hint={decision === "duplicate" ? "The tester is not told which finding or whose. They can ask the arbiter to compare." : decision === "reject" ? "The tester reads this and can ask the arbiter." : lower ? "Say why it is less serious than the tester says." : undefined} />
    </SendForm>
  );
}

const ASK: Record<string, string> = {
  rejected: "Say why this is a finding under the rules of the programme.", duplicate: "Say why this is not the same problem.",
  accepted: "Say why it is more serious than the owner says.", submitted: "The owner did not answer in time. Say what the arbiter should look at.",
};
export function DisputeForm({ programmeId, finding: f, onDone }: { programmeId: string; finding: Finding; onDone: () => void }) {
  const [text, setText] = useState("");
  return (
    <SendForm label="Ask the arbiter" submit="Ask the arbiter" done="The arbiter has your request" onSend={async () => { await outsideTesters.dispute(programmeId, f.id, text.trim()); onDone(); }}>
      <TextField label="Your statement" value={text} onChange={setText} rows={4} max={4000} hint={`${ASK[f.status] ?? ""} The arbiter then reads the whole finding. You can ask once, and their decision is final here.`} />
    </SendForm>
  );
}

export function ArbiterForm({ programmeId, finding: f, onDone }: { programmeId: string; finding: Finding; onDone: () => void }) {
  const onlySeverity = f.dispute_kind === "severity";
  const [accept, setAccept] = useState("yes");
  const [severity, setSeverity] = useState<Severity>(f.severity_final ?? f.severity_claimed);
  const [note, setNote] = useState("");
  const yes = onlySeverity || accept === "yes";
  return (
    <SendForm label="Decide about this finding" submit="Send the decision" done="Both sides have your decision"
      onSend={async () => { await outsideTesters.arbitrate(programmeId, f.id, { accept: yes, note: note.trim(), ...(yes ? { severity } : {}) }); onDone(); }}>
      {onlySeverity ? <p>The finding is accepted. You only decide how serious it is: keep it or raise it.</p>
        : <SegmentedControl label="Is this a finding?" value={accept} onChange={setAccept} options={[{ value: "yes", label: "It is a finding" }, { value: "no", label: f.duplicate_of ? "Already reported" : "It is not" }]} />}
      {yes && <SeverityField label="How serious is it" value={severity} onChange={setSeverity} from={onlySeverity ? f.severity_final ?? "low" : "low"} />}
      <TextField label="Your reasons" value={note} onChange={setNote} rows={4} max={4000} hint="Both sides read this. Your decision is final here." />
    </SendForm>
  );
}
