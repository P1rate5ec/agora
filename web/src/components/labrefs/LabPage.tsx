"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { labrefs, type Evidence, type Lab, type LabStatus } from "@/lib/api/labrefs";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState, PageHeader } from "@/components/ui";
import { SectionHeading, SegmentedControl, SwitchRow } from "@/components/kit";
import { Said } from "@/components/paperrooms/parts";
import { useAct } from "@/components/paperrooms/useAct";
import { EVIDENCE_WORDS, STATUS_WORDS } from "./words";
import { ReportContent } from "@/components/ReportContent";

const BACK = { href: "/references", label: "References" };

export function LabPage({ id }: { id: string }) {
  const lab = useApi(() => labrefs.lab(id), [id]);
  if (lab.error === "not found") return <><PageHeader title="Lab" back={BACK} /><EmptyState k="lack" title="This lab is not here" text="It may have been removed." actions={[{ label: "All labs", href: "/references" }]} /></>;
  return (
    <Async state={lab}>
      {(l) => (
        <>
          <PageHeader title={l.name} topBarTitle="Lab" showTitleOnPhone subtitle={l.institution || l.institution_domain || undefined} showSubtitleOnPhone back={BACK} />
          <div><ReportContent surface="labrefs:lab" id={l.id} what="this lab's name" /></div>
          <div className="stack pr-gap pr-narrow"><AskAbout lab={l} /><IWorkedThere lab={l} /></div>
        </>
      )}
    </Async>
  );
}

function AskAbout({ lab }: { lab: Lab }) {
  const router = useRouter();
  const may = useApi(() => labrefs.availability(lab.id), [lab.id]);
  const act = useAct();
  const [read, setRead] = useState(false);
  return (
    <section className="stack" aria-labelledby="ask-h">
      <SectionHeading id="ask-h" glyph="question">Ask people who worked there</SectionHeading>
      {may.data && !may.data.inquiry_allowed ? null : <ul className="lr-steps">
        <li>Agora asks people it knows worked with this lab. You are not told how many, or who said no.</li>
        <li>They answer five ready-made questions about mentoring, hours, authorship and funding.</li>
        <li>You and they appear under one-off names. Do not try to find out who they are, and do not pass on what you read.</li>
        <li>It is one person&rsquo;s experience, not a verdict. Answers arrive after a delay, or not at all.</li>
      </ul>}
      <Async state={may} skeletonCount={1}>
        {(m) => m.inquiry_allowed ? (
          <>
            <label className="check"><input type="checkbox" checked={read} onChange={(e) => setRead(e.target.checked)} /> <span>I have read this and will keep the answers to myself.</span></label>
            <div><button type="button" className="btn btn-primary" disabled={!read || act.busy} onClick={() => void act.run(async () => { await labrefs.ask(lab.id); router.push("/references"); })}>{act.busy ? "Asking…" : "Ask about this lab"}</button></div>
          </>
        ) : <p className="notice" role="note">{m.reason}</p>}
      </Async>
      <Said err={act.err} />
    </section>
  );
}

function IWorkedThere({ lab }: { lab: Lab }) {
  const mine = useApi(() => labrefs.affiliations(), []);
  const act = useAct();
  const [status, setStatus] = useState<LabStatus>("former");
  const [kind, setKind] = useState<Evidence>("coauthorship");
  const [open, setOpen] = useState(true);
  const known = mine.data?.find((a) => a.lab_id === lab.id && a.verified);
  return (
    <section className="stack" aria-labelledby="iwt-h">
      <SectionHeading id="iwt-h" glyph="trust">I worked there</SectionHeading>
      {known ? <p>Agora has checked that you worked with this lab. <Link href="/references?tab=labs">Change your choices</Link></p> : (
        <form className="stack" aria-label="I worked there" onSubmit={(e) => {
          e.preventDefault();
          void act.run(async () => {
            try { await labrefs.claim(lab.id, { status, evidence: kind, open_to_questions: open }); } catch (x) {
              if (x instanceof Error && x.message === "could not verify this affiliation") throw new Error("We could not check this. Look at whether your ORCID sign-in is connected and your publications are up to date, or try the other way.");
              throw x;
            }
            mine.reload();
          });
        }}>
          <p>Help the next person decide. Other members, including the lab, cannot see that you signed up.</p>
          <SegmentedControl label="When" value={status} onChange={(v) => { setStatus(v as LabStatus); setOpen(v === "former"); }} options={(["former", "current"] as const).map((v) => ({ value: v, label: STATUS_WORDS[v] }))} />
          {status === "current" && <p className="notice" role="note">If you still work there, being recognised could have consequences for you. Think it through before you say yes.</p>}
          <fieldset className="stack"><legend>How Agora can check it</legend>
            {(Object.keys(EVIDENCE_WORDS) as Evidence[]).map((k) => (
              <label key={k} className="check"><input type="radio" name="evidence" checked={kind === k} onChange={() => setKind(k)} /> <span>{EVIDENCE_WORDS[k].label}<br /><span className="small muted">{EVIDENCE_WORDS[k].hint}</span></span></label>
            ))}
          </fieldset>
          <SwitchRow label="People may ask me" hint="You decide again for every question. You can switch this off at any time." checked={open} onChange={(e) => setOpen(e.target.checked)} />
          <Said err={act.err} />
          <div><button className="btn btn-primary" disabled={act.busy}>{act.busy ? "Checking…" : "Check and sign up"}</button></div>
        </form>
      )}
    </section>
  );
}
