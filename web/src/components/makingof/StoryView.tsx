"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { makingof, type Claim, type Story } from "@/lib/api/makingof";
import { useApi } from "@/lib/useApi";
import { formatDay } from "@/lib/format";
import { Async, PageHeader, StatusTag } from "@/components/ui";
import { NowBox } from "@/components/kit";
import { AskButton, ConfirmButton } from "@/components/Confirm";
import { useAction } from "@/components/story/useAction";
import { ActionStatus } from "@/components/story/ActionStatus";
import { StoryEditor } from "./StoryEditor";
import { AI_NOTE, STATUS_LABEL, nextStep } from "./status";
import { ReportContent } from "@/components/ReportContent";

export function StoryView({ id }: { id: string }) {
  const state = useApi(() => makingof.get(id), [id]);
  const back = { href: "/making-of", label: "The Making Of" };
  return (
    <>
      {!state.data && <PageHeader title="Story" back={back} />}
      <Async state={state}>{(s) => <Loaded story={s} setStory={state.setData} reload={state.reload} />}</Async>
    </>
  );
}

function Loaded({ story: s, setStory, reload }: { story: Story; setStory: (s: Story) => void; reload: () => void }) {
  const router = useRouter();
  const action = useAction();
  // The version the words were taken from: saving over a newer one is refused, also on a second try.
  const [editing, setEditing] = useState<string | null>(null);
  const change = async (fn: () => Promise<Story>, ok: string) => {
    const worked = await action.run(async () => setStory(await fn()), ok);
    if (!worked) reload();  // someone else may have changed it
    return worked;
  };
  const save = async (claims: Claim[], title: string) => {
    if (await change(() => makingof.edit(s.id, claims, title, editing ?? s.version), "Saved. Everyone needed was asked to approve.")) setEditing(null);
  };
  const evidence = new Map(s.timeline.map((t) => [t.ref, t]));

  return (
    <div className="stack">
      <PageHeader title={s.title} back={{ href: "/making-of", label: "The Making Of" }} showTitleOnPhone
        subtitle={s.group_name} actions={<StatusTag status={s.status} label={STATUS_LABEL[s.status]} />} />
      <div aria-live="polite"><NowBox title={nextStep(s)} tone={s.can.approve ? "turn" : s.status === "published" ? "good" : "wait"} /></div>
      {AI_NOTE[s.ai_note] && <p className="small muted">{AI_NOTE[s.ai_note]}</p>}
      {s.missing_sources.length > 0 && <p className="small muted">Some records could not be read when this was drafted, so it may be incomplete. Draft it again later.</p>}
      <ActionStatus error={action.error} done={action.done} />

      {editing && s.can.edit ? <StoryEditor story={s} busy={action.busy} onSave={save} onCancel={() => setEditing(null)} /> : (
        <section className="card stack" aria-labelledby="mo-words">
          <h2 id="mo-words">The story</h2>
          <ol className="stack" style={{ margin: 0, paddingLeft: 18 }}>
            {s.claims.map((c, i) => (
              <li key={i}>
                <p style={{ margin: 0, overflowWrap: "anywhere" }}>{c.text}</p>
                <details className="small muted">
                  <summary>Evidence for line {i + 1}</summary>
                  <ul>{c.refs.map((r) => { const t = evidence.get(r); return t ? <li key={r} style={{ overflowWrap: "anywhere" }}>{formatDay(t.at)}: {t.who ? `${t.who}, ` : ""}{t.label}</li> : null; })}</ul>
                </details>
              </li>
            ))}
          </ol>
        </section>
      )}

      {!editing && (
        <div className="row">
          {s.can.approve && <button type="button" className="btn btn-primary" disabled={action.busy}
            onClick={() => change(() => makingof.approve(s.id, s.version), "Approved.")}>Approve these words</button>}
          {s.can.publish && <ConfirmButton label="Publish to the feed" question="Post this publicly under your name?" yesLabel="Publish" danger={false} className="btn-primary"
            onConfirm={async () => { await change(() => makingof.publish(s.id, s.version), "Published."); }} />}
          {s.can.edit && <button type="button" className="btn" onClick={() => setEditing(s.version)}>Edit the words</button>}
          {s.can.decline && <AskButton label={s.people.some((p) => p.me && p.approved) ? "Take back my approval" : "Say no"} prompt="Why? (optional)" submitLabel="Send" maxLength={300}
            onSubmit={async (note) => { await change(() => makingof.decline(s.id, note), "The others can see that you did not approve."); }} />}
          {s.can.redraft && <ConfirmButton label="Draft again" question="Replace the words with a new draft? Approvals are cleared." yesLabel="Draft again" danger={false}
            onConfirm={async () => { await change(() => makingof.redraft(s.id), "New draft ready."); }} />}
          {s.can.keep_private && <ConfirmButton label="Keep private" question="Keep this story off the feed?" yesLabel="Keep private" danger={false}
            onConfirm={async () => { await change(() => makingof.keepPrivate(s.id), "Kept private."); }} />}
          {s.can.reopen && <button type="button" className="btn" disabled={action.busy} onClick={() => change(() => makingof.reopen(s.id), "Reopened as a draft.")}>Reopen</button>}
          {s.can.unpublish && <ConfirmButton label="Take it down" question="Delete these posts from the feed?" yesLabel="Take down"
            onConfirm={async () => { await change(() => makingof.unpublish(s.id), "Taken down."); }} />}
          {s.can.delete && <ConfirmButton label="Delete story" question="Delete this story for everyone?" yesLabel="Delete"
            onConfirm={async () => { await action.run(async () => { await makingof.remove(s.id); router.push("/making-of"); }); }} />}
        </div>
      )}

      <section className="card stack" aria-labelledby="mo-people">
        <h2 id="mo-people">Who has to approve</h2>
        <ul className="stack plain">
          {s.people.map((p) => (
            <li key={p.user_id} className="spread">
              <span>{p.name}{p.me ? " (you)" : ""}{p.declined && p.note ? <span className="small muted"> said: {p.note}</span> : null}</span>
              <StatusTag status={p.approved ? "approved" : p.declined ? "declined" : "pending"} label={p.approved ? "Approved" : p.declined ? "Said no" : "Waiting"} />
            </li>
          ))}
        </ul>
      </section>

      <details className="card">
        <summary>Preview the post</summary>
        <p style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{s.preview}</p>
      </details>
      <details className="card">
        <summary>The record behind it ({s.timeline.length})</summary>
        <ul className="stack plain" style={{ marginTop: 8 }}>
          {s.timeline.map((t) => (
            <li key={t.ref} style={{ overflowWrap: "anywhere" }}>
              <span className="small muted">{formatDay(t.at)}</span> {t.who ? `${t.who}: ` : ""}{t.label}{t.private ? <span className="tag">shared privately</span> : null}
            </li>
          ))}
        </ul>
      </details>
      {s.rejected_claims.length > 0 && (
        <details className="card">
          <summary>Sentences the AI wrote that were left out ({s.rejected_claims.length})</summary>
          <ul>{s.rejected_claims.map((c, i) => <li key={i} style={{ overflowWrap: "anywhere" }}>{c.text} <span className="small muted">({c.why})</span></li>)}</ul>
        </details>
      )}
      <div><ReportContent surface="makingof:story" id={s.id} what="this story" /></div>
    </div>
  );
}
