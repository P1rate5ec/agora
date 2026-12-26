"use client";
import Link from "next/link";
import { useState } from "react";
import { ErrorState, Skeleton } from "@/components/kit";
import { BlockReport } from "@/components/BlockReport";
import { PageHeader, Tags } from "@/components/ui";
import { missingpiece, type PieceRequest } from "@/lib/api/missingpiece";
import { useApi } from "@/lib/useApi";
import { AnswerActions } from "./AnswerActions";
import { errText, Facts, PersonLine, PlainText } from "./common";
import { CloseSheet, Helpers } from "./Helpers";
import { MY_STATUS_LABELS, OFFER_LABELS, OUTCOME_LABELS, RequestMeta, RequestStatusTag } from "./RequestCard";
import { ReportContent } from "@/components/ReportContent";

const BACK = { href: "/missing-piece", label: "Missing Piece" };

/** /missing-piece/{id}: the author sees who offered; someone who was asked can answer. */
export function RequestDetail({ id }: { id: string }) {
  const state = useApi(() => missingpiece.get(id), [id]);
  if (state.error) {
    return (
      <div className="mp"><PageHeader title="Request" back={BACK} />
        <ErrorState onRetry={state.reload} message={/not found/i.test(state.error) ? "This request is closed, or it was never shared with you." : errText(new Error(state.error))} /></div>
    );
  }
  if (!state.data) return <div className="mp"><PageHeader title="Request" back={BACK} /><Skeleton variant="card" count={2} label="Loading the request" /></div>;
  const r = state.data;
  return (
    <div className="mp">
      <PageHeader title={r.title} topBarTitle="Request" showTitleOnPhone back={BACK} />
      <section className="card mp-card" aria-label="The request">
        <div className="mp-card-head">
          {r.mine ? <RequestMeta r={r} /> : <PersonLine id={r.author_id} name={r.author_name}>needs a missing piece</PersonLine>}
          <RequestStatusTag r={r} />
        </div>
        {!r.mine && <RequestMeta r={r} />}
        <PlainText text={r.description || "No details were added."} />
        <Tags items={r.skills} label="Skills needed" />
        <Facts rows={[["In return", r.offers.map((o) => OFFER_LABELS[o]).join(", ")]]} />
      </section>
      {r.mine ? <AuthorSide r={r} reload={state.reload} /> : <HelperSide r={r} reload={state.reload} />}
    </div>
  );
}

function AuthorSide({ r, reload }: { r: PieceRequest; reload: () => void }) {
  const helpers = useApi(() => missingpiece.helpers(r.id), [r.id]);
  const [closing, setClosing] = useState(false);
  const open = r.status === "open";
  return (
    <>
      <ul className="mp-steps" aria-label="So far">
        <li><strong>{r.asked ?? 0}</strong> asked</li><li><strong>{r.helping ?? 0}</strong> offered to help</li><li><strong>{r.declined ?? 0}</strong> said no</li>
      </ul>
      {!open && (
        <section className="card mp-card" aria-label="How it ended">
          <Facts rows={[["Did it work?", r.outcome ? OUTCOME_LABELS[r.outcome] : "You did not say"], ["Who helped", r.helper_name],
            ["The answer", r.resolution_note], ["Why it closed", r.status === "expired" ? "It was open for 60 days" : ""]]} />
        </section>
      )}
      <Helpers r={r} state={helpers} />
      {open && <div className="mp-acts"><button type="button" className="btn" disabled={!helpers.data} onClick={() => setClosing(true)}>Close this request</button>
        <span className="small muted">Found your answer, or no longer need it?</span></div>}
      {closing && <CloseSheet r={r} helpers={helpers.data ?? []} onClose={() => setClosing(false)} onDone={() => { setClosing(false); reload(); helpers.reload(); }} />}
    </>
  );
}

function HelperSide({ r, reload }: { r: PieceRequest; reload: () => void }) {
  const why = r.why && r.source !== "board" ? r.why : "";
  return (
    <>
      <section className="card mp-card" aria-label="Your answer">
        {why && <p className="mp-why">Why you: {why}{r.referred_by_name ? ` (${r.referred_by_name})` : ""}</p>}
        {r.my_status && r.my_status !== "pinged" && <p className="mp-text"><strong>{MY_STATUS_LABELS[r.my_status]}.</strong>{r.my_status === "helping" && ` ${r.author_name ?? "The author"} can now send you a connect request or invite you to a group.`}</p>}
        {r.my_note && <Facts rows={[["Your note", r.my_note]]} />}
        {r.status === "open" ? <AnswerActions r={r} onChange={reload} /> : <p className="mp-text">This request is closed. Thank you for offering.</p>}
        {r.my_status === "pinged" && <p className="small muted">Saying no is fine. We never ask you more than three times a week. <Link href="/missing-piece?tab=settings">Change what you are asked</Link></p>}
      </section>
      <div><ReportContent surface="missingpiece:request" id={r.id} what="this request" /></div>
      <BlockReport targetType="user" targetId={r.author_id} userId={r.author_id} name={r.author_name ?? "this person"} />
    </>
  );
}
