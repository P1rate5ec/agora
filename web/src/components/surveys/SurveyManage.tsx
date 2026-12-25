"use client";
import { formatAbsolute } from "@/lib/format";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { MAX_POLL_DAYS, QUESTION_LABELS, money, surveys, type OwnedSurvey, type PublishResult } from "@/lib/api/surveys";
import { useApi } from "@/lib/useApi";
import { Async, StatusTag } from "@/components/ui";
import { ResultsView } from "./ResultsView";
import { paymentLabel } from "./SurveyLists";
import { useOpenCheckout } from "@/components/payments/bits";
import { ConfirmButton } from "@/components/Confirm";
import { SurveyBuilder } from "./SurveyBuilder";
import { Discussion } from "./Discussion";

function downloadText(name: string, text: string, type: string) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

/** Owner view: status, payment and review state, reach bucket, publish / close / delete / export, results. */
export function SurveyManage({ survey, onChange }: { survey: OwnedSurvey; onChange: (s: OwnedSurvey) => void }) {
  const router = useRouter();
  const openCheckout = useOpenCheckout();
  const s = survey;
  const reach = useApi(() => (s.audience === "agora" ? surveys.reach(s.id) : Promise.resolve(null)), [s.id, s.audience]);
  const results = useApi(() => (s.status === "draft" ? Promise.resolve(null) : surveys.results(s.id)), [s.id, s.status]);
  const [publishOut, setPublishOut] = useState<PublishResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  const pricing = useApi(() => (s.audience === "agora" && s.status === "draft" ? surveys.pricing() : Promise.resolve(null)), [s.id, s.status]);
  const needsPay = s.audience === "agora" && !s.paid;
  const price = pricing.data ? money((s.sponsored ? pricing.data.sponsored_survey : pricing.data.agora_survey).price_minor, pricing.data.currency) : null;
  const payOff = needsPay && pricing.data?.paid_available === false;

  async function act(fn: () => Promise<void>) {
    setBusy(true);
    setErr(null);
    try { await fn(); } catch (x) {
      // 402 carries the checkout in the error detail.
      const d = (x as { detail?: unknown }).detail as PublishResult | undefined;
      if (d && typeof d === "object" && d.status === "payment_required") setPublishOut(d);
      else setErr(x instanceof Error ? x.message : "Something went wrong");
    } finally { setBusy(false); }
  }
  const publish = () => act(async () => {
    const out = await surveys.publish(s.id);
    setPublishOut(out);
    if (out.status !== "payment_required") onChange(await surveys.get(s.id));
  });
  const close = () => act(async () => onChange(await surveys.close(s.id)));
  const remove = () => act(async () => {
    await surveys.remove(s.id);
    router.push("/surveys");
  });
  const extend = () => act(async () => onChange(await surveys.extend(s.id, 7)));
  const duplicate = () => act(async () => {
    const copy = await surveys.duplicate(s.id);
    router.push(`/surveys/${encodeURIComponent(copy.id)}`);
  });
  const exportCsv = () => act(async () => downloadText(`survey-${s.id}.csv`, await surveys.exportCsv(s.id), "text/csv"));
  const exportJson = () => act(async () => downloadText(`survey-${s.id}.json`, JSON.stringify(await surveys.exportJson(s.id), null, 2), "application/json"));

  if (editing && s.status === "draft") {
    return (
      <div className="stack">
        <div><button type="button" className="btn btn-sm btn-ghost" onClick={() => setEditing(false)}>Stop editing</button></div>
        <SurveyBuilder initial={s} onCreated={(next) => { onChange(next); setEditing(false); }} />
      </div>
    );
  }
  const next = s.status === "draft" ? (needsPay ? "Check your questions, then pay and publish. Nobody can see a draft." : "Check your questions, then publish. Nobody can see a draft.")
    : s.status === "in_review" ? "Agora staff are reviewing it. You will be notified; if it is refused you get a refund."
    : s.status === "live" ? (s.audience === "group" ? "Group members can answer. Totals appear after you close the poll." : "Members can answer. Totals update in groups of answers, a little behind.")
    : s.status === "paused" ? "Paused while Agora staff look at reports from members."
    : s.status === "closed" ? "Closed. No more answers can be added or withdrawn."
    : "Agora took this down. It cannot be published again.";

  return (
    <div className="stack">
      <section className="card stack" aria-label="Survey status">
        <div className="spread"><h2>{s.title || "Untitled draft"}</h2><StatusTag status={s.status} /></div>
        <p className="small muted">{next}</p>
        <dl className="kv">
          <div><dt>Audience</dt><dd>{s.audience === "group" ? "Anonymous poll in a group" : s.sponsored ? `Agora-wide, sponsored by ${s.sponsor_name}` : "Agora-wide"}</dd></div>
          <div><dt>Payment</dt><dd>{paymentLabel(s)}</dd></div>
          {s.sponsored && <div><dt>Review</dt><dd>{s.review_status ? <StatusTag status={s.review_status} /> : "Not submitted"}{s.review_reason ? ` · ${s.review_reason.replace(/_/g, " ")}` : ""}{s.review_note ? `: ${s.review_note}` : ""}</dd></div>}
          {reach.data && <div><dt>Likely reach</dt><dd>{reach.data.reach} opted-in members</dd></div>}
          <div><dt>Results shown after</dt><dd>{s.min_k} answers</dd></div>
          {s.closes_at && <div><dt>{s.status === "closed" ? "Closed" : "Closes"}</dt><dd>{formatAbsolute(s.closes_at)}</dd></div>}
          {s.audience === "agora" && <div><dt>Data kept</dt><dd>{s.retention_days} days after closing{s.raw_export ? " · anonymous rows downloadable" : ""}</dd></div>}
          <div><dt>Reactions</dt><dd>{s.likes} likes · {s.dislikes} dislikes</dd></div>
        </dl>
        {publishOut?.status === "payment_required" && (
          <div className="alert" role="status">
            <p>Posting costs {money(publishOut.price_minor, publishOut.currency)}. Your wallet is short by {money(publishOut.shortfall_minor, publishOut.currency)}.</p>
            {publishOut.checkout.url && <p><button type="button" className="btn btn-sm btn-primary" onClick={() => act(async () => openCheckout(publishOut.checkout.url!))}>Top up wallet</button></p>}
            <p className="small muted">You come back to Agora after paying. Then open this survey again and publish it. Your draft is kept.</p>
          </div>
        )}
        {publishOut?.status === "in_review" && <p className="alert" role="status">Paid. Agora is reviewing your sponsored survey; you will be notified. If it is refused you get a refund.</p>}
        {err && <p role="alert" className="alert alert-error">{err}</p>}
        {s.status === "draft" && payOff && <p className="notice" role="note">Billing is not available yet, so this survey cannot be published. Your draft is kept.</p>}
        <div className="row">
          {s.status === "draft" && (needsPay
            ? <ConfirmButton label="Pay and publish" danger={false} className="btn-primary" disabled={busy || payOff} yesLabel={price ? `Pay ${price}` : "Pay"}
                question={price ? `Post this survey for ${price}? It is charged once, from the wallet you chose.` : "Post this survey? The posting price is charged once."} onConfirm={publish} />
            : <button type="button" className="btn btn-primary" disabled={busy} onClick={publish}>Publish</button>)}
          {s.status === "draft" && <button type="button" className="btn" disabled={busy} onClick={() => setEditing(true)}>Edit draft</button>}
          {s.status === "live" && s.audience === "group" && s.duration_days + 7 <= MAX_POLL_DAYS && <button type="button" className="btn" disabled={busy} onClick={extend}>Keep open 7 more days</button>}
          {["live", "paused", "in_review"].includes(s.status) && <ConfirmButton label="Close now" danger={false} disabled={busy} yesLabel="Close it"
            question={s.status === "in_review" ? "Withdraw it from review? You get the price back and it never runs." : "Close now? It cannot be reopened."} onConfirm={close} />}
          {s.status === "closed" && <button type="button" className="btn btn-sm" disabled={busy} onClick={exportJson}>Download summary (JSON)</button>}
          {s.status === "closed" && s.raw_export && <button type="button" className="btn btn-sm" disabled={busy} onClick={exportCsv}>Download answers (CSV)</button>}
          <button type="button" className="btn btn-sm" disabled={busy} onClick={duplicate}>Duplicate</button>
          <ConfirmButton label="Delete survey and answers" disabled={busy} yesLabel="Delete" question="Delete this survey and every answer? This cannot be undone." onConfirm={remove} />
        </div>
      </section>
      <section className="card stack" aria-label="Questions">
        <h2>Questions</h2>
        <ol>{s.questions.map((q) => <li key={q.id}>{q.text} <span className="small muted">({QUESTION_LABELS[q.type]}{q.required ? "" : ", optional"})</span></li>)}</ol>
      </section>
      {s.status !== "draft" && (
        <section aria-label="Results" className="stack">
          <h2>Results</h2>
          <Async state={results}>{(r) => (r ? <ResultsView results={r} /> : null)}</Async>
        </section>
      )}
      {s.status !== "draft" && <Discussion id={s.id} />}
    </div>
  );
}
