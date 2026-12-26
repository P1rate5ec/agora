"use client";
import { StatusTag } from "@/components/ui";
import Link from "next/link";
import { useState } from "react";
import { handover, type Offer } from "@/lib/api/handover";
import { useApi } from "@/lib/useApi";
import { ConfirmButton } from "@/components/Confirm";
import { Skeleton, ErrorState, EmptyState, YourTurn } from "@/components/kit";
import { DIVIDED, PLAIN_LIST, Problem, useAction } from "./common";
import { ReportContent } from "@/components/ReportContent";

const STATUS: Record<Offer["status"], string> = {
  offered: "New", interested: "Waiting for the group's terms", terms_proposed: "Terms to read", agreed: "Agreed",
  declined: "You said no", closed: "Closed", ended: "Ended by the group",
};

export function OfferCard({ o, onDone }: { o: Offer; onDone: () => void }) {
  const { busy, error, run } = useAction();
  const [notice, setNotice] = useState<string | null>(null);
  const act = (fn: () => Promise<Offer>) => run(async () => { setNotice((await fn()).notice ?? null); onDone(); });
  return (
    <div className="stack">
      <div className="spread">
        <strong>{o.title ?? o.teaser}</strong>
        {o.status === "offered" || o.status === "terms_proposed" ? <YourTurn>{STATUS[o.status]}</YourTurn> : <StatusTag status={o.status} label={STATUS[o.status]} />}
      </div>
      {o.summary && <p style={{ margin: 0, whiteSpace: "pre-wrap" }}>{o.summary}</p>}
      <p className="small muted" style={{ margin: 0 }}>{[o.status !== "agreed" && `Credit offered: ${o.credit_offered}`, o.group_name].filter(Boolean).join(" · ")}</p>
      {o.terms && (
        <div role="group" aria-label="Credit terms">
          <p className="small muted" style={{ margin: 0 }}>{o.status === "agreed" ? "Agreed terms" : "Terms offered to you"}</p>
          <p style={{ margin: 0, whiteSpace: "pre-wrap" }}>{o.terms}</p>
        </div>
      )}
      {o.status === "terms_proposed" && (
        <p className="small muted" style={{ margin: 0 }}>Accepting records these terms and shows you the project. It is not a legal contract or legal advice.</p>
      )}
      {o.status === "offered" && (
        <p className="small muted" style={{ margin: 0 }}>If you say you are interested, the group sees your name and can send you credit terms. You see who they are once you agree.</p>
      )}
      {o.status === "agreed" && o.contact && (
        <p style={{ margin: 0 }}>Next step: get in touch with <Link href={`/profile/${o.contact.user_id}`}>{o.contact.display_name}</Link>.</p>
      )}
      {notice && <p role="status" className="notice">{notice}</p>}
      <Problem text={error} />
      <div className="row">
        {o.status === "offered" && <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={() => void act(() => handover.interest(o.id, true))}>I am interested</button>}
        {o.status === "offered" && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void act(() => handover.interest(o.id, false))}>Not for me</button>}
        {o.status === "terms_proposed" && (
          <>
            <ConfirmButton label="Accept these terms" danger={false} className="btn-sm btn-primary" question="Accept exactly the terms shown?" yesLabel="Yes, accept"
              onConfirm={async () => { await act(() => handover.accept(o.id, true, o.terms_version)); }} />
            <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void act(() => handover.accept(o.id, false, o.terms_version))}>Decline terms</button>
          </>
        )}
        {(o.status === "interested" || o.status === "terms_proposed") && (
          <ConfirmButton label="Step back" question="Withdraw your interest?" yesLabel="Yes, withdraw"
            onConfirm={async () => { await act(() => handover.interest(o.id, false)); }} />
        )}
      </div>
      <div><ReportContent surface="handover:agreement" id={o.id} what="this offer" /></div>
    </div>
  );
}

export function Offers() {
  const offers = useApi(() => handover.offers(), []);
  const board = useApi(() => handover.board(), []);
  const { busy, error, run } = useAction();
  const open = (board.data ?? []).filter((l) => !l.my_status || l.my_status === "offered");
  const reload = () => { offers.reload(); board.reload(); };
  return (
    <div className="stack">
      <section className="card" aria-label="Offers for me">
        <h2>Offers for me</h2>
        {offers.error ? <ErrorState message={offers.error} onRetry={offers.reload} />
          : offers.loading || !offers.data ? <Skeleton variant="row" count={2} label="Loading offers" />
          : offers.data.length === 0 ? <EmptyState compact text="No offers yet. Look at the open board below." />
          : <ul className="stack" style={PLAIN_LIST}>{offers.data.map((o, i) => <li key={o.id} style={DIVIDED(i)}><OfferCard o={o} onDone={reload} /></li>)}</ul>}
      </section>
      <section className="card stack" aria-label="Open board">
        <h2>Open board</h2>
        <p className="small muted">Work that needs finishing. The group stays unnamed until you have agreed terms.</p>
        <Problem text={error} />
        {board.error ? <ErrorState message={board.error} onRetry={board.reload} />
          : board.loading || !board.data ? <Skeleton variant="row" count={2} label="Loading the board" />
          : open.length === 0 ? <EmptyState compact text="Nothing on the board right now." />
          : (
            <ul className="stack" style={PLAIN_LIST}>
              {open.map((l, i) => (
                <li key={l.id} className="spread" style={DIVIDED(i)}>
                  <div>
                    <strong>{l.teaser}</strong>
                    <div className="small muted">Credit offered: {l.credit_offered}</div>
                    <ReportContent surface="handover:project" id={l.id} what="this project" />
                  </div>
                  <ConfirmButton label="Offer to finish it" danger={false} question="The group will see your name. Offer?" yesLabel="Yes, offer"
                    disabled={busy} onConfirm={async () => { if (await run(() => handover.offerToFinish(l.id))) reload(); }} />
                </li>
              ))}
            </ul>
          )}
      </section>
    </div>
  );
}
