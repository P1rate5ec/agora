"use client";
// One study, step by step: what happens now and the one thing to do, the steps, the agreed terms, and the way out.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { blindValidation, type PublicRecord, type Study } from "@/lib/api/blindvalidation";
import { ApiError } from "@/lib/api/http";
import { useApi } from "@/lib/useApi";
import { AskButton, ConfirmButton } from "@/components/Confirm";
import { Async, PageHeader } from "@/components/ui";
import { day, ErrorLine, NowCard, SendForm, Steps, useAct } from "@/components/trust/parts";
import css from "@/components/trust/trust.module.css";
import { AnswerInvitation, AnswerProtocol, SendResult } from "./LabActions";
import { DateField, dateValue } from "./NewStudy";
import { OpenedStudy, PublishBox, PublishedRecord } from "./Outcome";
import { PackageView } from "./PackageParts";
import { FundStudy, InviteLab, KeyBackup, OpenPrediction, SealPrediction, SendProtocol } from "./TeamActions";
import { deadlineLine, endOfDay, isEnded, isOver, nowTitle, paymentLine, priceText, studySteps } from "./words";
import { ReportContent } from "@/components/ReportContent";

const HOME = "/blind-validation";
type Loaded = { study: Study; record?: undefined } | { record: PublicRecord; study?: undefined };

/** A study the member takes part in; for everybody else (or `published`) the public record. */
async function load(id: string, published: boolean): Promise<Loaded> {
  if (published) return { record: await blindValidation.record(id) };
  try {
    return { study: await blindValidation.get(id) };
  } catch (e) {
    if (!(e instanceof ApiError) || e.status !== 404) throw e;
    try { return { record: await blindValidation.record(id) }; } catch { throw e; }
  }
}

export function StudyPage({ id, published = false }: { id: string; published?: boolean }) {
  const state = useApi(() => load(id, published), [id, published]);
  const router = useRouter();
  const back = { href: HOME, label: "Blind Validation" };
  if (!state.data) return <><PageHeader title="Study" back={back} /><Async state={state} skeleton="card" skeletonCount={2}>{() => null}</Async></>;
  if (state.data.record) return <PublishedRecord record={state.data.record} />;
  return <StudyView study={state.data.study} onChange={(study) => state.setData({ study })} reload={state.reload} onLeft={() => router.push(HOME)} />;
}

function StudyView({ study: s, onChange, reload, onLeft }: { study: Study; onChange: (s: Study) => void; reload: () => void; onLeft: () => void }) {
  const p = { study: s, onChange };
  const can = (a: Study["actions"][number]) => s.actions.includes(a);
  const when = deadlineLine(s);
  const waiting = !isOver(s) && s.state !== "opened" && s.waiting_on !== s.your_role;
  const payout = waiting && s.your_role === "lab" && s.state === "protocol_agreed" && !!s.deal_id;
  return (
    <>
      <PageHeader title={s.title} subtitle={[s.your_role === "team" ? "Your study" : `You are the lab for ${s.team_name ?? "this team"}`, s.field].filter(Boolean).join(" · ")}
        topBarTitle="Study" showTitleOnPhone showSubtitleOnPhone back={{ href: HOME, label: "Blind Validation" }} />
      <div className={css.sections}>
        <NowCard title={nowTitle(s)}>
          {when && <p className="muted">{when}</p>}
          {s.change_request && s.state === "lab_accepted" && <blockquote className={css.box} style={{ margin: "0 0 12px" }}><p className={css.text}>{s.change_request}</p></blockquote>}
          {s.state === "draft" && can("seal_prediction") && <SealPrediction {...p} />}
          {can("invite_lab") && <InviteLab {...p} />}
          {s.state === "lab_accepted" && can("send_protocol") && <SendProtocol {...p} />}
          {can("fund") && <FundStudy study={s} onDone={reload} />}
          {can("open_prediction") && <OpenPrediction {...p} />}
          {can("accept") && <AnswerInvitation {...p} onLeft={onLeft} />}
          {can("agree_protocol") && <AnswerProtocol {...p} />}
          {can("submit_result") && <SendResult {...p} />}
          {s.state === "opened" && !s.published && <PublishBox {...p} />}
          {s.published && <p><Link href={`${HOME}/${encodeURIComponent(s.id)}?view=published`}>See the published record</Link></p>}
          {isEnded(s) && <>{s.ended_note && <p className={css.text}>{s.ended_note}</p>}<p className="muted">Nothing was opened or published.</p></>}
          {payout && <p>The team can only pay once you have a payout account at the card partner. <Link href={`/escrow/${encodeURIComponent(s.deal_id!)}`}>Set it up in the agreement</Link></p>}
          {waiting && <p className="muted" style={{ margin: 0 }}>{payout ? "If you have one, there is nothing" : "Nothing"} to do for you now. You get a notification when it is your turn.</p>}
        </NowCard>
        <div><ReportContent surface="blindvalidation:study" id={s.id} what="this study" mine={s.your_role === "team"} /></div>
        {s.state === "opened" && <OpenedStudy {...p} />}
        <section><h2>Steps</h2><Steps steps={studySteps(s)} label="Steps of this study" /></section>
        {s.protocol_sha256 && !can("agree_protocol") && <Protocol study={s} />}
        <Terms study={s} />
        <Manage study={s} onChange={onChange} onLeft={onLeft} />
      </div>
    </>
  );
}

function Protocol({ study }: { study: Study }) {
  const [open, setOpen] = useState(false);
  const agreed = !["lab_accepted", "protocol_sealed"].includes(study.state);
  return (
    <section>
      <h2>Protocol</h2>
      <p className="muted">{agreed ? "Agreed by both sides. It can no longer change." : `Version ${study.protocol_version}, not agreed yet.`}</p>
      {open ? <ProtocolText id={study.id} version={study.protocol_version} /> : <button type="button" className="btn btn-sm" onClick={() => setOpen(true)}>Read the protocol</button>}
    </section>
  );
}
function ProtocolText({ id, version }: { id: string; version: number }) {
  const state = useApi(() => blindValidation.protocol(id), [id, version]);
  return <Async state={state} skeleton="card" skeletonCount={1}>{(d) => <PackageView b64={d.protocol_b64} title="Protocol" empty="" />}</Async>;
}

function Terms({ study: s }: { study: Study }) {
  return (
    <section>
      <h2>Terms</h2>
      <dl className="kv">
        <div><dt>Team</dt><dd>{s.team_name ?? "A former member"}</dd></div>
        <div><dt>Lab</dt><dd>{s.lab_name ?? (s.lab_id ? "A former member" : "Not chosen yet")}</dd></div>
        <div><dt>Price</dt><dd>{priceText(s)}{s.price_minor > 0 && <>. {paymentLine(s)}{s.deal_id && <> <Link href={`/escrow/${encodeURIComponent(s.deal_id)}`}>See the agreement</Link></>}</>}</dd></div>
        {s.result_deadline && <div><dt>Result due</dt><dd>{day(s.result_deadline)}</dd></div>}
        <div><dt>Prediction</dt><dd>{s.custody === "team" ? "Only the team can open it." : "Agora opens it together with the result. It is stored encrypted, and Agora holds the key."}</dd></div>
        <div><dt>Publication</dt><dd>{s.publish_rule}</dd></div>
      </dl>
      {s.price_minor > 0 && <p className="muted small" style={{ marginTop: 12 }}>{s.payment_rule}</p>}
    </section>
  );
}

/** What is possible beside the main step: a new deadline, a backup key, a new prediction, and leaving. */
function Manage({ study: s, onChange, onLeft }: { study: Study; onChange: (s: Study) => void; onLeft: () => void }) {
  const can = (a: Study["actions"][number]) => s.actions.includes(a);
  const [due, setDue] = useState("");
  const [again, setAgain] = useState<null | "date" | "prediction" | "protocol">(null);
  const act = useAct();
  const set = (fn: () => Promise<Study>, done: string) => async () => { await act.run(async () => onChange(await fn()), done); };
  const replacePrediction = can("seal_prediction") && s.state === "prediction_sealed";
  const replaceProtocol = can("send_protocol") && s.state === "protocol_sealed";
  const backup = s.your_role === "team" && s.custody === "team" && !!s.prediction_sealed_at && !isOver(s) && s.state !== "opened";
  if (!backup && !["set_deadline", "cancel", "withdraw_invitation", "withdraw"].some((a) => can(a as "cancel")) && !replacePrediction) return null;
  return (
    <section>
      <h2>Manage</h2>
      <div className={css.form}>
        {backup && <KeyBackup study={s} />}
        {again === "date" && can("set_deadline") && (
          <SendForm label="Change the date" submit="Save the date" busyLabel="Saving…" done="The date is saved" onSend={async () => { onChange(await blindValidation.setDeadline(s.id, endOfDay(due))); setDue(""); setAgain(null); }}>
            <DateField label="New date for the result" value={due} onChange={setDue} required min={dateValue(1)} max={dateValue(729)} hint={s.state === "protocol_agreed" ? "You can only move it later now." : undefined} />
          </SendForm>)}
        {(can("set_deadline") || replacePrediction || replaceProtocol) && !again && <div className="row">
          {can("set_deadline") && <button type="button" className="btn btn-sm" onClick={() => setAgain("date")}>Change the due date</button>}
          {replacePrediction && <button type="button" className="btn btn-sm" onClick={() => setAgain("prediction")}>Replace the prediction</button>}
          {replaceProtocol && <button type="button" className="btn btn-sm" onClick={() => setAgain("protocol")}>Replace the protocol</button>}
        </div>}
        {again === "prediction" && replacePrediction && <SealPrediction study={s} onChange={(n) => { setAgain(null); onChange(n); }} />}
        {again === "protocol" && replaceProtocol && <SendProtocol study={s} onChange={(n) => { setAgain(null); onChange(n); }} />}
        <div className="row">
          {can("withdraw_invitation") && <ConfirmButton label="Withdraw the invitation" question="Withdraw it? You cannot ask this lab again." yesLabel="Withdraw" onConfirm={set(() => blindValidation.withdrawInvitation(s.id), "Invitation withdrawn")} />}
          {can("cancel") && <ConfirmButton label="Cancel the study" question="Cancel for good? Nothing is opened or published." yesLabel="Cancel the study" onConfirm={set(() => blindValidation.cancel(s.id), "The study is cancelled")} />}
          {can("withdraw") && <AskButton label="Leave the study" prompt="Why are you leaving? The team reads this." submitLabel="Leave" danger required onSubmit={async (note) => { if (await act.run(() => blindValidation.withdraw(s.id, note), "You left the study")) onLeft(); }} />}
        </div>
        <ErrorLine error={act.error} />
      </div>
    </section>
  );
}
