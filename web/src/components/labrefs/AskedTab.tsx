"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { labrefs, type Affiliation, type Ask, type Asker } from "@/lib/api/labrefs";
import { formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { BottomSheet, CardTitle, SectionHeading, Switch } from "@/components/kit";
import { PlainList, Said } from "@/components/paperrooms/parts";
import { useAct } from "@/components/paperrooms/useAct";
import { STATUS_WORDS } from "./words";

/** What Agora could check about the person who asks, in both directions: a warning is as useful as a tick. */
export function AskerFacts({ who }: { who: Pick<Asker, "orcid_confirmed" | "same_institution"> }) {
  return (
    <ul className="lr-facts small" aria-label="What Agora could check">
      <li>{who.orcid_confirmed ? "Signed in with ORCID." : "Has not signed in with ORCID, so Agora knows less about them."}</li>
      {who.same_institution && <li><strong>Uses an address at the lab&rsquo;s own institution.</strong> They may know the people involved.</li>}
      <li>Agora cannot rule out that they are asking for someone at the lab.</li>
    </ul>
  );
}

export function AskedTab() {
  const inbox = useApi(() => labrefs.inbox(), []);
  const threads = useApi(() => labrefs.threads(), []);
  const [accepting, setAccepting] = useState<Ask | null>(null);
  const act = useAct();
  return (
    <div className="stack pr-gap">
      <section className="stack" aria-labelledby="in-h">
        <SectionHeading id="in-h" glyph="bell">Questions for you</SectionHeading>
        <Async state={inbox} empty={(d) => d.length === 0} emptyState={<EmptyState compact k="answer" title="No questions right now" text="When someone asks about a lab you worked with, it shows up here." />}>
          {(rows) => (
            <PlainList label="Questions for you">
              {rows.map((a) => (
                <li key={a.invite_id} className="card stack">
                  <div><CardTitle>{a.lab.name}</CardTitle><p className="small muted">{a.candidate.pen_name} is thinking about joining · until {formatDay(`${a.answer_by}T12:00:00`)}</p></div>
                  <AskerFacts who={a.candidate} />
                  <div className="row"><button type="button" className="btn btn-sm btn-primary" onClick={() => setAccepting(a)}>Answer</button>
                    <ConfirmButton label="No thanks" danger={false} className="btn-sm btn-ghost" question="Decline? Nobody is told." yesLabel="Decline" onConfirm={() => act.run(() => labrefs.respond(a.invite_id, false)).then((yes) => { if (yes) inbox.reload(); })} /></div>
                </li>
              ))}
            </PlainList>
          )}
        </Async>
        <Said err={act.err} />
      </section>
      {(threads.error || (threads.data?.length ?? 0) > 0) && (
        <section className="stack" aria-labelledby="th-h">
          <SectionHeading id="th-h" glyph="talk">Conversations where you answer</SectionHeading>
          <Async state={threads}>{(rows) => (
            <PlainList label="Conversations where you answer">
              {rows.map((t) => <li key={t.id} className="card"><CardTitle><Link href={`/references/conversations/${encodeURIComponent(t.id)}`}>{t.lab_name}</Link></CardTitle><p className="small muted">{t.status === "closed" ? "Ended" : t.answered ? "Answered" : "Waiting for your answers"}</p></li>)}
            </PlainList>
          )}</Async>
        </section>
      )}
      <BottomSheet open={accepting !== null} onClose={() => setAccepting(null)} title="Before you answer">{accepting && <BeforeYouAnswer ask={accepting} />}</BottomSheet>
    </div>
  );
}

function BeforeYouAnswer({ ask }: { ask: Ask }) {
  const router = useRouter();
  const act = useAct();
  const [read, setRead] = useState(false);
  return (
    <div className="stack">
      <ul className="lr-steps">
        <li>You get a one-off name. The asker sees that name and that Agora checked you worked with the lab, nothing else.</li>
        <li>Agora waits a day or more before passing your answers on, so nobody can tell when you wrote them.</li>
        <li>What you say can still give you away. Leave out years, projects, places and anything only you would know. How you write is recognisable too.</li>
        <li>Say what you lived through yourself, truthfully. Do not repeat rumours.</li>
        <li>You can leave questions out, end the conversation, and take your answers back later. The asker may have read them by then.</li>
        <li>Agora does not show who you are, but could be ordered to by a court.</li>
      </ul>
      <AskerFacts who={ask.candidate} />
      <label className="check"><input type="checkbox" checked={read} onChange={(e) => setRead(e.target.checked)} /> <span>I have read this.</span></label>
      <Said err={act.err} />
      <div><button type="button" className="btn btn-primary" disabled={!read || act.busy} onClick={() => void act.run(async () => {
        const r = await labrefs.respond(ask.invite_id, true);
        router.push(`/references/conversations/${encodeURIComponent(r.thread_id ?? "")}`);
      })}>{act.busy ? "One moment…" : "Go to the questions"}</button></div>
    </div>
  );
}

export function MyLabs() {
  const state = useApi(() => labrefs.affiliations(), []);
  return (
    <Async state={state} empty={(d) => d.length === 0} emptyState={<EmptyState k="study" title="You have not signed up for a lab" text="Find a lab you worked with and let Agora check it." actions={[{ label: "Find a lab", href: "/references" }]} />}>
      {(rows) => <PlainList label="Labs I worked with">{rows.map((a) => <LabRow key={a.id} a={a} reload={state.reload} />)}</PlainList>}
    </Async>
  );
}

function LabRow({ a, reload }: { a: Affiliation; reload: () => void }) {
  const act = useAct();
  const after = (yes: boolean) => { if (yes) reload(); };
  return (
    <li className="card stack">
      <div><CardTitle as="h2"><Link href={`/references/labs/${encodeURIComponent(a.lab_id)}`}>{a.lab_name || "A lab that was removed"}</Link></CardTitle>
        <p className="small muted">{STATUS_WORDS[a.status]}{a.verified ? " · Checked by Agora" : ""}</p></div>
      {a.verified ? (
        <label className="spread"><span>People may ask me</span><Switch checked={a.open_to_questions} disabled={act.busy} onChange={(e) => { const on = e.target.checked; void act.run(() => labrefs.setOpen(a.id, on)).then(after); }} /></label>
      ) : <p className="notice" role="note">Agora can no longer check this, so nobody is sent to you. Open the lab to try again.</p>}
      <div><ConfirmButton label="Remove" question="Remove yourself from this lab? No new questions will reach you." yesLabel="Remove" onConfirm={() => act.run(() => labrefs.removeAffiliation(a.id)).then(after)} /></div>
      <Said err={act.err} />
    </li>
  );
}
