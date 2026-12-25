"use client";
import { useState } from "react";
import { SCALES, labrefs, type Answers, type Scale, type Thread } from "@/lib/api/labrefs";
import { formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState, PageHeader } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { BottomSheet, SectionHeading, SegmentedControl, Select } from "@/components/kit";
import { Said } from "@/components/paperrooms/parts";
import { useAct } from "@/components/paperrooms/useAct";
import { AskerFacts } from "./AskedTab";
import { AGAIN, AGAIN_WORDS, QUESTIONS, REPORT_REASONS } from "./words";

const day = (d: string) => formatDay(`${d}T12:00:00`);

export function AnswersView({ a }: { a: Answers }) {
  return (
    <dl className="kv" aria-label="Answers">
      {SCALES.map((k) => <div key={k}><dt>{QUESTIONS[k].ask}</dt><dd>{a[k] ? `${a[k]} of 5` : <span className="muted">Left out</span>}</dd></div>)}
      <div><dt>{AGAIN}</dt><dd>{a.would_join_again ? AGAIN_WORDS[a.would_join_again] : <span className="muted">Left out</span>}</dd></div>
    </dl>
  );
}

export function ConversationPage({ id }: { id: string }) {
  const state = useApi(() => labrefs.thread(id), [id]);
  const back = { href: state.data?.you.role === "member" ? "/references?tab=asked" : "/references", label: "References" };
  if (state.error === "not found") return <><PageHeader title="Conversation" back={back} /><EmptyState k="lack" title="This conversation is not here" text="It may have ended and been deleted." actions={[{ label: "References", href: "/references" }]} /></>;
  return <Async state={state}>{(t) => <Conversation t={t} back={back} reload={state.reload} />}</Async>;
}

function Conversation({ t, back, reload }: { t: Thread; back: { href: string; label: string }; reload: () => void }) {
  const [reporting, setReporting] = useState(false);
  const act = useAct();
  const asker = t.you.role === "candidate";
  const open = t.status === "open";
  const end = (takeBack: boolean) => act.run(() => labrefs.end(t.id, takeBack)).then((yes) => { if (yes) reload(); });
  return (
    <>
      <PageHeader title={t.counterpart.pen_name} topBarTitle="Conversation" showTitleOnPhone showSubtitleOnPhone back={back} subtitle={`About ${t.lab?.name ?? "a lab"}`} />
      <div className="stack pr-gap pr-narrow">
        <div className="stack">
          {asker ? <p>{t.counterpart.verified}. They answer under a one-off name.</p>
            : <AskerFacts who={{ orcid_confirmed: Boolean(t.counterpart.orcid_confirmed), same_institution: Boolean(t.counterpart.same_institution) }} />}
          <p className="small muted">You appear as {t.your_name}. {open ? `Ends on ${day(t.ends_on)}.` : "This conversation has ended and will be deleted."}</p>
          {t.taken_back && <p className="notice" role="note">The other person ended this conversation and took back what they wrote.</p>}
        </div>
        {(asker || !t.answers_editable) && !t.taken_back && (
          <section className="stack" aria-labelledby="ans-h"><SectionHeading id="ans-h" glyph="answer">{asker ? "Their answers" : "Your answers"}</SectionHeading>
            {t.answers ? <AnswersView a={t.answers} /> : <p className="muted">{open && asker ? "They agreed to answer. You get a notification when the answers are here." : "No answers were given."}</p>}
            {asker && t.answers && <p className="small muted">One person&rsquo;s experience. Please do not share it.</p>}</section>
        )}
        {!asker && t.answers_editable && <AnswerForm t={t} onSaved={reload} />}
        {(t.free_text_open || t.messages.length > 0) && <Messages t={t} reload={reload} />}
        <div className="row">
          {open && <ConfirmButton label="End the conversation" question={asker ? "End it? They cannot write to you any more." : "End it? It is over for you at once. The asker keeps what was passed on, and sees the end one to three days later, so the moment does not point to you."} yesLabel="End it" onConfirm={() => end(false)} />}
          {!asker && t.answers && <ConfirmButton label="Take back my answers" question="Take back everything you wrote here? It disappears for the asker one to three days from now, so the moment does not point to you. They may have read it already." yesLabel="Take back" onConfirm={() => end(true)} />}
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => setReporting(true)}>Report</button>
        </div>
        {open && <p className="small muted">Blocking somebody does not end a conversation here, because that would show who is behind the name. To stop, end it.</p>}
        <Said err={act.err} />
      </div>
      <BottomSheet open={reporting} onClose={() => setReporting(false)} title="Report this conversation" description="Agora staff can then read it. They do not see who either of you is."><Report t={t} onDone={() => { setReporting(false); reload(); }} /></BottomSheet>
    </>
  );
}

const SCALE_OPTIONS = [...[1, 2, 3, 4, 5].map((n) => ({ value: String(n), label: String(n) }))];

function AnswerForm({ t, onSaved }: { t: Thread; onSaved: () => void }) {
  const act = useAct();
  const [v, setV] = useState<Answers>(t.answers ?? {});
  const some = SCALES.some((k) => v[k]) || Boolean(v.would_join_again);
  return (
    <section className="stack" aria-labelledby="af-h">
      <SectionHeading id="af-h" glyph="answer">Your answers</SectionHeading>
      <p>Answer only what you want to. {t.answers_passed_on ? <>Saved. You can change them until they are passed on around {day(t.answers_passed_on)}.</> : "You can change your answers until they are passed on."}</p>
      <form aria-label="Your answers" onSubmit={(e) => { e.preventDefault(); void act.run(() => labrefs.answer(t.id, v), "Saved.").then((yes) => { if (yes) onSaved(); }); }}>
        {SCALES.map((k: Scale) => (
          <div key={k} className="lr-scale">
            <div className="spread"><span>{QUESTIONS[k].ask}</span>{v[k] && <button type="button" className="btn btn-sm btn-ghost" aria-label={`Leave out: ${QUESTIONS[k].ask}`} onClick={() => setV({ ...v, [k]: null })}>Leave out</button>}</div>
            <SegmentedControl size="sm" label={`${QUESTIONS[k].ask} 1 is ${QUESTIONS[k].low.toLowerCase()}, 5 is ${QUESTIONS[k].high.toLowerCase()}`} value={v[k] ? String(v[k]) : ""} onChange={(x) => setV({ ...v, [k]: Number(x) })} options={SCALE_OPTIONS} />
            <div className="spread small muted" aria-hidden="true"><span>{QUESTIONS[k].low}</span><span>{QUESTIONS[k].high}</span></div>
          </div>
        ))}
        <div className="lr-scale">
          <div className="spread"><span>{AGAIN}</span>{v.would_join_again && <button type="button" className="btn btn-sm btn-ghost" aria-label={`Leave out: ${AGAIN}`} onClick={() => setV({ ...v, would_join_again: null })}>Leave out</button>}</div>
          <SegmentedControl size="sm" label={AGAIN} value={v.would_join_again ?? ""} onChange={(x) => setV({ ...v, would_join_again: x as "yes" })} options={(["yes", "unsure", "no"] as const).map((x) => ({ value: x, label: AGAIN_WORDS[x] }))} />
        </div>
        <div className="stack pr-pad"><Said err={act.err} ok={act.ok} /><div><button className="btn btn-primary" disabled={!some || act.busy}>{act.busy ? "Saving…" : t.answers ? "Save changes" : "Save my answers"}</button></div></div>
      </form>
    </section>
  );
}

function Messages({ t, reload }: { t: Thread; reload: () => void }) {
  const act = useAct();
  return (
    <section className="stack" aria-labelledby="msg-h">
      <SectionHeading id="msg-h" glyph="talk">Messages</SectionHeading>
      <ul className="stack pr-list" aria-label="Messages">
        {t.messages.map((m) => <li key={m.id} className={`lr-msg${m.mine ? " is-mine" : ""}`}><p className="pr-text">{m.body}</p><p className="small muted">{m.mine ? "You" : t.counterpart.pen_name} · {day(m.day)}{m.waiting ? " · passed on later" : ""}</p></li>)}
      </ul>
      {t.free_text_open && (
        <form className="stack" aria-label="Write a message" onSubmit={(e) => {
          e.preventDefault();
          const form = e.currentTarget;
          const body = String(new FormData(form).get("body") ?? "").trim();
          void act.run(() => labrefs.write(t.id, body)).then((yes) => { if (yes) { form.reset(); reload(); } });
        }}>
          <div className="field"><label htmlFor="lr-body">Message</label><textarea id="lr-body" name="body" rows={3} required maxLength={4000} aria-describedby="lr-bh" />
            <span id="lr-bh" className="hint">{t.you.role === "member" ? "No names, years or projects, please. Your way of writing can be recognised too. Passed on within some hours." : "Do not ask who they are, or for anything that would show it."}</span></div>
          <Said err={act.err} />
          <div><button className="btn btn-primary btn-sm" disabled={act.busy}>{act.busy ? "Sending…" : "Send"}</button></div>
        </form>
      )}
    </section>
  );
}

function Report({ t, onDone }: { t: Thread; onDone: () => void }) {
  const act = useAct();
  const [reason, setReason] = useState("harassment");
  return (
    <form className="stack" aria-label="Report" onSubmit={(e) => {
      e.preventDefault();
      const fd = new FormData(e.currentTarget);
      void act.run(() => labrefs.report(t.id, { reason, details: String(fd.get("details") ?? "").trim(), close: fd.get("close") === "on" })).then((yes) => { if (yes) onDone(); });
    }}>
      <div className="field"><label htmlFor="rp-r">What is wrong</label><Select id="rp-r" value={reason} onChange={setReason} options={REPORT_REASONS} /></div>
      <div className="field"><label htmlFor="rp-d">What happened (optional)</label><textarea id="rp-d" name="details" rows={3} maxLength={1000} aria-describedby="rp-h" /><span id="rp-h" className="hint">Leave out who you are.</span></div>
      {t.status === "open" && <label className="check"><input type="checkbox" name="close" defaultChecked /> <span>Also end the conversation</span></label>}
      <Said err={act.err} />
      <div><button className="btn btn-danger" disabled={act.busy}>{act.busy ? "Sending…" : "Send the report"}</button></div>
    </form>
  );
}
