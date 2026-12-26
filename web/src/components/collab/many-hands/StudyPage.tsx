"use client";
import { PageHeader, StatusTag } from "@/components/ui";
import { ErrorState, NowBox, Skeleton } from "@/components/kit";
import { Notices } from "@/components/FeatureScreen";
import { useApi } from "@/lib/useApi";
import { manyhands, type Study } from "./api";
import { fieldList, limitsOf, TYPE_LABELS } from "./data";
import { NOTICE } from "./Home";
import { LabPanel } from "./LabPanel";
import { ProposerPanel } from "./ProposerPanel";
import { day, STATUS_LABEL, timeLeft } from "./text";
import { ReportContent } from "@/components/ReportContent";

/** One sentence: where the study stands and who has to act. */
export function nextStep(s: Study): string {
  const you = s.you;
  if (s.status === "draft") return "Only you can see this draft. Next: freeze it to open it to labs.";
  if (s.status === "cancelled") return `This study was cancelled${s.cancelled_reason ? `: ${s.cancelled_reason}` : ""}. No data is pooled or shown.`;
  if (s.status === "released") return "Results are released. Next: write the paper.";
  if (s.release_ready) return "All conditions are met. The results can be released now.";
  if (s.past_deadline) {
    const short = `The deadline passed with fewer than ${s.min_labs} labs' data. Everything stays sealed.`;
    return you.role === "proposer" ? `${short} Next, you: move the deadline or cancel.`
      : you.status === "accepted" && you.signer ? `${short} You can still send your data, marked late.` : short;
  }
  if (you.role === "lab" && you.status === "accepted") {
    return you.signer ? `Next, you: run the protocol and send your data by ${day(s.deadline)}.` : "Your lab has signed up and has not sent data yet.";
  }
  if (you.role === "lab" && you.status === "submitted") return "Your data is sealed. Waiting for the other labs or the deadline.";
  if (you.role === "proposer") {
    return s.labs_signed < s.min_labs ? `Next, you: invite labs. At least ${s.min_labs} must sign.` : "Waiting for the labs to send their data.";
  }
  return s.status === "recruiting" ? "Open to labs: read the protocol and terms, then sign up." : "Sign-ups are closed.";
}

function Plan({ s }: { s: Study }) {
  return (
    <div className="stack">
      {s.summary && <p>{s.summary}</p>}
      <details className="card" open={s.you.role !== "proposer"}>
        <summary>Protocol</summary>
        <p style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{s.protocol || "No protocol written yet."}</p>
        {!!s.materials.length && <><h3>Materials</h3><ul>{s.materials.map((m, i) => <li key={i}>{m}</li>)}</ul></>}
        {!!s.required_methods.length && <p className="small">Methods needed: {s.required_methods.join(", ")}</p>}
      </details>
      <details className="card">
        <summary>Data each lab returns</summary>
        <ul>
          {fieldList(s.data_schema).map(([name, f]) => (
            <li key={name}><strong>{name}</strong>: {TYPE_LABELS[f.type].toLowerCase()}, {limitsOf(f)}{(f.required ?? true) ? "" : ", optional"}{f.help ? `. ${f.help}` : ""}</li>
          ))}
        </ul>
      </details>
      <details className="card" open={s.you.role === "visitor" || s.you.role === "invited"}>
        <summary>Authorship terms</summary>
        <p style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{s.terms}</p>
      </details>
    </div>
  );
}

const BACK = { href: "/many-hands", label: "Many Hands" };

export function StudyPage({ id }: { id: string }) {
  const study = useApi(() => manyhands.get(id), [id]);
  const s = study.data;
  return (
    <>
      {!s && <PageHeader title="Study" back={BACK} />}
      {study.error && !s ? <ErrorState message={study.error} onRetry={study.reload} />
        : !s ? <Skeleton variant="card" count={2} label="Loading study" />
        : (
          <div className="stack">
            <PageHeader title={s.title} topBarTitle="Study" showTitleOnPhone back={BACK} />
            <p className="row small">
              <StatusTag status={s.status} label={STATUS_LABEL[s.status]} />
              <span>Proposed by {s.proposer_name}</span>
              <span>{s.labs_signed} of {s.target_labs} lab places taken, {s.min_labs} needed</span>
              <span>Data due {day(s.deadline)}{s.status === "recruiting" || s.status === "closed" ? ` (${timeLeft(s.deadline)})` : ""}</span>
            </p>
            <NowBox title={<span role="status">{nextStep(s)}</span>} tone="wait" />
            <Plan s={s} />
            {s.you.role === "proposer" ? <ProposerPanel study={s} reload={study.reload} /> : <LabPanel study={s} reload={study.reload} />}
            <Notices items={[NOTICE]} />
            <div><ReportContent surface="manyhands:study" id={s.id} what="this study" mine={s.you.role === "proposer"} /></div>
          </div>
        )}
    </>
  );
}
