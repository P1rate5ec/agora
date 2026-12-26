"use client";
import { useState } from "react";
import { publishing, type Desk } from "@/lib/api/publishing";
import { ConfirmButton } from "@/components/Confirm";
import { SectionHeading } from "@/components/kit";
import { CheckReport } from "./CheckReport";
import { Decisions } from "./JournalPanel";
import { Reader } from "./Reader";
import { Doi, Problem, ReviewCard, useAct } from "./parts";
import { SUBMISSION } from "./words";
import { ReportContent } from "@/components/ReportContent";

type Choice = "accept" | "revise" | "reject";
const CHOICES: { id: Choice; label: string; text: string }[] = [
  { id: "accept", label: "Accept", text: "Every author is asked to agree; then the editor in chief publishes it." },
  { id: "revise", label: "Ask for a revision", text: "The authors revise, get another review round, post the new version and send it back." },
  { id: "reject", label: "Do not accept", text: "The authors can still improve it or go to another journal." },
];

function Decide({ d, reload }: { d: Desk; reload: () => void }) {
  const { error, run } = useAct();
  const [choice, setChoice] = useState<Choice | "">("");
  const [why, setWhy] = useState("");
  const only = d.status === "revise" ? CHOICES.filter((c) => c.id === "reject") : CHOICES;
  const left = 20 - why.trim().length;
  return (
    <section className="card stack pub-now" aria-label="Your decision">
      <SectionHeading glyph="decide">Your decision</SectionHeading>
      {d.status === "revise" && <p>The authors are working on a revision. You can wait, or end it here.</p>}
      <fieldset className="pub-choices"><legend className="sr-only">Decision</legend>
        {only.map((c) => <label key={c.id} className="pub-choice"><input type="radio" name="decision" checked={choice === c.id} onChange={() => setChoice(c.id)} /><span><strong>{c.label}</strong><span>{c.text}</span></span></label>)}
      </fieldset>
      <div className="field"><label htmlFor="dk-why">Reasons, for the authors</label><textarea id="dk-why" rows={6} maxLength={5000} value={why} onChange={(e) => setWhy(e.target.value)} /><p className="hint">{left > 0 ? "Write at least a full sentence. " : ""}The authors read this with your name. It cannot be changed later.</p></div>
      <Problem text={error} />
      <div><ConfirmButton label="Send the decision" danger={false} className="btn-primary" disabled={!choice || left > 0} question={`Send "${CHOICES.find((c) => c.id === choice)?.label ?? ""}" to the authors?`} yesLabel="Send it"
        onConfirm={async () => { await run(async () => { await publishing.decide(d.journal_id, d.id, choice as Choice, why.trim()); reload(); }, "The authors were told"); }} /></div>
    </section>
  );
}

function state(d: Desk): string {
  const waiting = d.consents.filter((c) => !c.agreed).map((c) => c.name);
  switch (d.status) {
    case "selected": return d.can.includes("decide") ? "Read the paper, its reviews and the checks, then decide." : "The editors are deciding.";
    case "revise": return "The authors are revising. It comes back here when they send it.";
    case "accepted": return waiting.length ? `Accepted. Waiting for ${waiting.join(", ")} to agree.` : d.can.includes("publish") ? "Every author agreed. You can publish it." : "Every author agreed. The editor in chief publishes it.";
    case "published": return "Published in this journal.";
    case "rejected": return "Not accepted.";
    case "withdrawn": return "The authors took it back.";
  }
}

/** The editor desk: one paper with its reviews, the checks, earlier decisions and the next step. */
export function DeskPage({ d, reload }: { d: Desk; reload: () => void }) {
  const { error, run } = useAct();
  return (
    <div className="stack">
      <p className="muted" style={{ margin: 0 }}>{d.paper.authors.join(", ")} · {SUBMISSION[d.status]}{d.paper.version ? ` · version ${d.paper.version}` : ""}{d.paper.doi && <> · <Doi doi={d.paper.doi} isTest={/^10\.(5072|5555)\//.test(d.paper.doi)} /></>}</p>
      <p className="card" role="status">{state(d)}</p>
      <div className="pub-two">
        <section className="card stack" aria-label="The paper">
          <SectionHeading glyph="read">The paper</SectionHeading>
          <p className="pub-label">Abstract</p><p className="pub-plain">{d.paper.abstract}</p>
          <Reader content={d.paper.content} format={d.paper.format} label="Paper" />
          <div><ReportContent surface="publishing:manuscript" id={d.paper.manuscript_id} what="this paper" /></div>
          {d.paper.references.length > 0 && <details><summary>References ({d.paper.references.length})</summary><ol>{d.paper.references.map((r, i) => <li key={i}>{r}</li>)}</ol></details>}
        </section>
        <div className="stack">
          {d.can.includes("decide") && <Decide d={d} reload={reload} />}
          {d.can.includes("publish") && <section className="card stack pub-now" aria-label="Publish"><SectionHeading glyph="point">Publish</SectionHeading><p>The article appears on the journal&rsquo;s page for good. Its text can no longer change.</p><Problem text={error} />
            <div><ConfirmButton label="Publish the article" danger={false} className="btn-primary" question="Publish this article now? This cannot be undone." yesLabel="Publish" onConfirm={async () => { await run(async () => { await publishing.publish(d.journal_id, d.id); reload(); }, "Published"); }} /></div></section>}
          {d.doi && <p className="card">Article: <Doi doi={d.doi} isTest={d.is_test} /></p>}
          <section className="stack" aria-label="Reviews"><SectionHeading glyph="diagnose">Reviews</SectionHeading>{d.reviews.map((r) => <ReviewCard key={r.id} review={r} />)}</section>
          <section className="card stack" aria-label="Automatic checks"><SectionHeading glyph="verify">Automatic checks</SectionHeading><p className="small muted">Hints, not a verdict. Only editors see them here.</p><CheckReport report={d.integrity} links={false} /></section>
          {d.decisions.length > 0 && <section className="card stack" aria-label="Decisions"><SectionHeading>Decisions so far</SectionHeading><Decisions rows={d.decisions} /></section>}
        </div>
      </div>
    </div>
  );
}
