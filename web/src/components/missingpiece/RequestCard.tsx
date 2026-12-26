"use client";
import Link from "next/link";
import { CardTitle } from "@/components/kit";
import { StatusTag, Tags } from "@/components/ui";
import { When } from "@/lib/format/When";
import type { MyStatus, OfferCode, Outcome, PieceRequest } from "@/lib/api/missingpiece";
import { AnswerActions } from "./AnswerActions";
import { PersonLink, PlainText } from "./common";

export const OFFER_LABELS: Record<OfferCode, string> = {
  acknowledgement: "A thank-you in the paper", coauthorship: "Co-authorship, if it fits", skill_swap: "Help in return", paid: "Paid",
};
export const OUTCOME_LABELS: Record<Outcome, string> = { solved: "It is solved", partly: "It helped, partly", not_solved: "It did not work" };
export const MY_STATUS_LABELS: Record<MyStatus, string> = {
  pinged: "Waiting for you", helping: "You offered to help", declined: "You said no", referred: "You suggested someone", withdrawn: "You took your offer back",
};
const STATUS_LABELS = { open: "Open", resolved: "Solved", closed: "Closed", expired: "Closed after 60 days" } as const;

export function RequestStatusTag({ r }: { r: PieceRequest }) {
  if (!r.mine && r.my_status) return <StatusTag status={r.my_status === "pinged" ? "pending" : r.my_status} label={MY_STATUS_LABELS[r.my_status]} />;
  return <StatusTag status={r.status} label={STATUS_LABELS[r.status]} />;
}

export function RequestMeta({ r }: { r: PieceRequest }) {
  return (
    <p className="mp-meta">
      {!r.mine && <><PersonLink id={r.author_id} name={r.author_name} /> · </>}
      <When at={r.created_at} />{r.field && ` · ${r.field}`}{r.group_name && ` · for ${r.group_name}`}
      {r.mine && ` · ${r.visibility === "board" ? "on the open board" : "only people we ask can see it"}`}
    </p>
  );
}

/** One request in a list. `answers` adds the buttons for someone who may answer it. */
export function RequestCard({ r, answers = false, onChange }: { r: PieceRequest; answers?: boolean; onChange?: () => void }) {
  const href = `/missing-piece/${encodeURIComponent(r.id)}`;
  return (
    <article className="card mp-card">
      <div className="mp-card-head">
        <CardTitle as="h2"><Link href={href}>{r.title}</Link></CardTitle>
        <RequestStatusTag r={r} />
      </div>
      <RequestMeta r={r} />
      <PlainText text={r.description} clamp />
      <Tags items={r.skills} label="Skills needed" />
      {r.why && r.my_status === "pinged" && <p className="mp-why">Why you: {r.why}</p>}
      {r.mine && r.status === "open" && (
        <p className="mp-meta">{r.helping
          ? <strong><Link href={href}>{r.helping === 1 ? "1 person offered to help" : `${r.helping} people offered to help`}</Link></strong>
          : r.asked ? `Asked ${r.asked} ${r.asked === 1 ? "person" : "people"}. No offer yet.` : "Nobody asked yet. We keep looking."}</p>
      )}
      {answers && !r.mine && onChange && <AnswerActions r={r} onChange={onChange} compact />}
    </article>
  );
}
