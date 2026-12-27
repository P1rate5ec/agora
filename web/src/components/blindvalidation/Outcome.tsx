"use client";
// After opening: prediction and result side by side, each side's reading, and publication. Also the public record.
import { useState } from "react";
import { blindValidation, type PublicRecord, type Reading, type Readings, type ReadingValue, type Study } from "@/lib/api/blindvalidation";
import { useApi } from "@/lib/useApi";
import { ConfirmButton } from "@/components/Confirm";
import { Async, PageHeader } from "@/components/ui";
import { SegmentedControl, toast } from "@/components/kit";
import { day, ErrorLine, SendForm, TextField, useAct } from "@/components/trust/parts";
import css from "@/components/trust/trust.module.css";
import { PackageView } from "./PackageParts";
import { READING } from "./words";

const NO_PREDICTION = "The team did not open its prediction in time, so it was withheld.";

function Pair({ prediction, result, withheld }: { prediction: string | null; result: string | null; withheld: boolean }) {
  return (
    <div className={css.pair}>
      <PackageView b64={prediction} title="Prediction" empty={withheld ? NO_PREDICTION : "The prediction is no longer available."} />
      <PackageView b64={result} title="Result" empty="The result is no longer available." />
    </div>
  );
}

function ReadingRow({ who, r }: { who: string; r?: Reading }) {
  return <div><dt>{who}</dt><dd>{r ? <>{READING[r.reading]}{r.note && <><br /><span className="muted">{r.note}</span></>}</> : <span className="muted">No reading yet</span>}</dd></div>;
}
export function ReadingsView({ readings, team, lab }: { readings: Readings; team: string; lab: string }) {
  return <dl className="kv"><ReadingRow who={team} r={readings.team} /><ReadingRow who={lab} r={readings.lab} /></dl>;
}

export function OpenedStudy({ study, onChange }: { study: Study; onChange: (s: Study) => void }) {
  const state = useApi(() => blindValidation.opened(study.id), [study.id, study.readings.opened_late]);
  return (
    <section className="card">
      <h2>What was predicted and what was found</h2>
      <Async state={state} skeleton="card" skeletonCount={1}>{(o) => <Pair prediction={o.prediction_b64} result={o.result_b64} withheld={o.prediction_withheld} />}</Async>
      {!!study.readings.opened_late && <p className="muted" style={{ marginTop: 12 }}>The prediction was opened late, after the result was shown.</p>}
      <h3 style={{ marginTop: 24 }}>How each side reads it</h3>
      <ReadingsView readings={study.readings} team={study.team_name ?? "The team"} lab={study.lab_name ?? "The lab"} />
      {study.actions.includes("add_reading") && <AddReading key={study.id} study={study} onChange={onChange} />}
    </section>
  );
}

function AddReading({ study, onChange }: { study: Study; onChange: (s: Study) => void }) {
  const mine = study.readings[study.your_role];
  const [open, setOpen] = useState(!mine);
  const [value, setValue] = useState<ReadingValue>(mine?.reading ?? "unclear");
  const [note, setNote] = useState(mine?.note ?? "");
  if (!open) return <p style={{ marginTop: 12 }}><button type="button" className="btn btn-sm" onClick={() => setOpen(true)}>Change your reading</button></p>;
  return (
    <div style={{ marginTop: 16 }}>
      <SendForm label="Your reading" submit="Save your reading" busyLabel="Saving…"
        onSend={async () => { onChange(await blindValidation.addReading(study.id, value, note)); toast({ message: "Your reading is saved", tone: "success" }); setOpen(false); }}>
        <p style={{ fontWeight: 500 }}>Did the prediction hold?</p>
        <SegmentedControl label="Did the prediction hold?" value={value} onChange={(v) => setValue(v as ReadingValue)}
          options={[{ value: "held", label: "It held" }, { value: "did_not_hold", label: "It did not" }, { value: "unclear", label: "Unclear" }]} />
        <TextField label="Why" value={note} onChange={setNote} rows={3} max={500} required={false} hint="Shown with the published outcome, next to the other side's reading." />
      </SendForm>
    </div>
  );
}

export function PublishBox({ study, onChange }: { study: Study; onChange: (s: Study) => void }) {
  const act = useAct();
  const can = study.actions.includes("publish");
  return (
    <>
      <p>{study.publish_rule}</p>
      {can ? <ConfirmButton label="Publish now" question="Agree to publish now? It goes out as soon as both sides agree." yesLabel="Agree" danger={false} className="btn-primary"
        onConfirm={async () => { await act.run(async () => onChange(await blindValidation.publish(study.id)), "Thank you"); }} />
        : <p className="muted">You agreed to publish. It goes out when the other side agrees, or on {day(study.publish_at)}.</p>}
      <ErrorLine error={act.error} />
    </>
  );
}

/** What everybody signed in can read about a published study. */
export function PublishedRecord({ record: r }: { record: PublicRecord }) {
  const team = r.team_name ?? "A member", lab = r.lab_name ?? "A lab";
  return (
    <>
      <PageHeader title={r.title} subtitle={`${r.field ? `${r.field}. ` : ""}Published ${day(r.published_at)}`} topBarTitle="Published study" showTitleOnPhone showSubtitleOnPhone back={{ href: "/blind-validation", label: "Blind Validation" }} />
      <div className={css.sections}>
        <p style={{ margin: 0 }}>{team} predicted, {lab} measured without knowing the prediction. {r.paid ? "The lab was paid for the work, not for the outcome." : "The study was unpaid."}</p>
        <Pair prediction={r.prediction_b64} result={r.result_b64} withheld={r.prediction_withheld} />
        {!!r.readings.opened_late && <p className="muted">The team opened its prediction late, after the result was shown.</p>}
        <section><h2>How each side reads it</h2><ReadingsView readings={r.readings} team={team} lab={lab} /></section>
        <section><h2>Protocol</h2><PackageView b64={r.protocol_b64} title="Agreed before the experiment" empty="The protocol is no longer available." /></section>
        <section><h2>Dates</h2>
          <dl className="kv">
            <div><dt>Prediction sealed</dt><dd>{day(r.prediction_sealed_at)}</dd></div>
            <div><dt>Opened together</dt><dd>{day(r.opened_at)}</dd></div>
          </dl>
        </section>
        <p className="notice" role="note">Agora checks the order of events and that the two sides are independent. It does not check the quality of the experiment.</p>
      </div>
    </>
  );
}
