"use client";
import { useState } from "react";
import { publishing } from "@/lib/api/publishing";
import { ConfirmButton } from "@/components/Confirm";
import { SectionHeading } from "@/components/kit";
import type { PanelProps } from "./Workspace";
import { Deposits, PostForm } from "./PostPanel";
import { Problem, useAct } from "./parts";
import { whatNow } from "./words";

/** An author confirms this exact version. Shown wherever their answer is what the others wait for. */
function ConfirmAuthorship({ m, onChange, go }: PanelProps) {
  const { busy, error, run } = useAct();
  const [orcid, setOrcid] = useState(m.me.orcid_consent);
  const latest = m.versions.at(-1);
  if (!latest) return null;
  return (
    <div className="stack" role="group" aria-label="Confirm your authorship">
      <p>You are listed as an author. Read version {latest.number}, check the details, your name and your role, then confirm that you did part of the work and stand behind it. This is what will be public:</p>
      <dl className="kv"><div><dt>Title</dt><dd>{m.title}</dd></div><div><dt>Authors</dt><dd>{m.authors.filter((a) => !a.gone).map((a) => a.name).join(", ")}</dd></div><div><dt>Licence</dt><dd>{m.license}</dd></div></dl>
      {m.orcid_ready && <label className="check"><input type="checkbox" checked={orcid} onChange={(e) => setOrcid(e.target.checked)} /> When it is posted, also add it to my ORCID record</label>}
      <Problem text={error} />
      <div className="row">
        <button type="button" className="btn btn-primary" disabled={busy} onClick={() => run(async () => { await publishing.confirm(m.id, latest.id, m.approval, orcid); onChange(); }, "Confirmed")}>I agree with version {latest.number}</button>
        <button type="button" className="btn btn-ghost" onClick={() => go("text")}>Read the text</button>
        <button type="button" className="btn btn-ghost" onClick={() => go("details")}>See the details</button>
      </div>
    </div>
  );
}

/** Where the manuscript stands, whose turn it is, and the one or two actions that move it on. */
export function NowCard(p: PanelProps) {
  const { m, onChange, go } = p;
  const { busy, error, run } = useAct();
  const can = new Set(m.can);
  return (
    <section className="card stack pub-now" aria-label="What happens now">
      <SectionHeading glyph="point">What happens now</SectionHeading>
      <p role="status">{whatNow(m)}</p>
      {m.status === "withdrawn" && m.withdrawn_reason && <p><strong>Reason given:</strong> {m.withdrawn_reason}</p>}
      {can.has("confirm") && <ConfirmAuthorship {...p} />}
      <Deposits {...p} />
      {can.has("post") && <PostForm {...p} />}
      <Problem text={error} />
      <div className="row">
        {can.has("mark_ready") && <button type="button" className="btn btn-primary" disabled={busy} onClick={() => run(async () => onChange(await publishing.ready(m.id)), "Every author was asked to confirm")}>Text is final: ask the authors</button>}
        {can.has("edit") && m.missing.map((k) => <button key={k} type="button" className="btn" onClick={() => go(k === "abstract" ? "details" : k)}>{{ text: "Write the text", abstract: "Add the abstract", authors: "List the authors" }[k]}</button>)}
        {can.has("reopen") && <button type="button" className="btn" disabled={busy} onClick={() => run(async () => onChange(await publishing.reopen(m.id)), "Back to draft")}>Back to draft</button>}
        {can.has("invite") && <button type="button" className="btn" onClick={() => go("reviews")}>{m.status === "preprint_posted" ? "Invite reviewers" : "Reviews and reviewers"}</button>}
        {can.has("close_round") && <ConfirmButton label="Close this round" danger={false} question={`Close round ${m.round}? Open invitations end. Reviewers who said yes can still send theirs until you start a revision.`} yesLabel="Close the round"
          onConfirm={async () => { await run(async () => onChange(await publishing.closeRound(m.id)), "The round is closed"); }} />}
        {can.has("revise") && <button type="button" className="btn" onClick={() => go("text")}>Write the revision</button>}
        {can.has("submit_journal") && <button type="button" className="btn" onClick={() => go("journal")}>Send to a journal</button>}
        {m.status === "accepted" && m.journals_enabled && <button type="button" className="btn btn-primary" onClick={() => go("journal")}>See the journal&rsquo;s answer</button>}
      </div>
    </section>
  );
}
