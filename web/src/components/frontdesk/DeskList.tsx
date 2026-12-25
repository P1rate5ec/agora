"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { frontdesk, type Desk } from "@/lib/api/frontdesk";
import { useApi } from "@/lib/useApi";
import { useAction } from "@/lib/useAction";
import { CardTitle, SectionHeading, toast } from "@/components/kit";
import { Async, EmptyState } from "@/components/ui";
import { paperLine, STATUS_LABELS, waitingText } from "./words";

/** The desks I run or help with, invitations to help, and opening a new one. */
export function DeskList() {
  const state = useApi(() => frontdesk.mine(), []);
  return (
    <div className="stack">
      <Async state={state}>
        {(desks) => {
          const invited = desks.filter((d) => d.role === "invited");
          const mine = desks.filter((d) => d.role !== "invited");
          return (
            <div className="stack">
              {invited.map((d) => <InviteCard key={d.id} desk={d} onChange={state.reload} />)}
              {mine.length === 0
                ? <EmptyState k="receive" title="No desk yet" text="Open one for a paper you wrote. Readers can then ask you what the paper left out, and the best answers stay on its page." />
                : mine.map((d) => <DeskCard key={d.id} desk={d} />)}
              <OpenDesk />
            </div>
          );
        }}
      </Async>
    </div>
  );
}

function DeskCard({ desk }: { desk: Desk }) {
  return (
    <article className="card stack">
      <div>
        <CardTitle as="h2"><Link href={`/front-desk?desk=${encodeURIComponent(desk.id)}`}>{desk.title}</Link></CardTitle>
        <p className="small muted">{paperLine(desk)}</p>
      </div>
      <div className="row">
        <span className={`tag${desk.status === "active" ? "" : " tag-accent"}`}>{STATUS_LABELS[desk.status]}</span>
        {desk.away && desk.status === "active" && <span className="tag">You are away</span>}
        {desk.role === "helper" && <span className="tag">You help</span>}
        {(desk.waiting ?? 0) > 0 && <strong className="small">{waitingText(desk.waiting!)}</strong>}
      </div>
    </article>
  );
}

function InviteCard({ desk, onChange }: { desk: Desk; onChange: () => void }) {
  const act = useAction();
  return (
    <article className="card stack" aria-label={`Invitation to help with ${desk.title}`}>
      <p><strong>{desk.desk_owner?.display_name || "An author"}</strong> asks you to help answer readers of <strong>{desk.title}</strong>.</p>
      <p className="small muted">You would see the questions and all notes, private ones too. You can leave at any time.</p>
      {act.error && <p role="alert" className="alert alert-error small">{act.error}</p>}
      <div className="row">
        <button type="button" className="btn btn-primary btn-sm" disabled={act.busy}
          onClick={async () => { if (await act.run(() => frontdesk.accept(desk.id))) { toast("You can now help on this desk."); onChange(); } }}>Accept</button>
        <button type="button" className="btn btn-ghost btn-sm" disabled={act.busy}
          onClick={async () => { if (await act.run(() => frontdesk.leave(desk.id))) onChange(); }}>No thanks</button>
      </div>
    </article>
  );
}

function OpenDesk() {
  const router = useRouter();
  const act = useAction();
  const [identifier, setIdentifier] = useState("");
  async function submit(e: FormEvent) {
    e.preventDefault();
    const d = await act.run(() => frontdesk.create(identifier.trim()));
    if (d) router.push(`/front-desk?desk=${encodeURIComponent(d.id)}`);
  }
  return (
    <form className="card stack" onSubmit={submit} aria-label="Open a desk">
      <SectionHeading glyph="new">Open a desk</SectionHeading>
      <div className="field">
        <label htmlFor="fd-paper">Your paper</label>
        <input id="fd-paper" value={identifier} onChange={(e) => setIdentifier(e.target.value)} required maxLength={400} autoComplete="off" placeholder="10.1234/example or arXiv:2601.01234" aria-describedby="fd-paper-h" />
        <p id="fd-paper-h" className="hint">A DOI, an arXiv number, or a link to the paper. The page opens once we can see that you are one of its authors.</p>
      </div>
      {act.error && <p role="alert" className="alert alert-error small">{act.error}</p>}
      <div><button type="submit" className="btn btn-primary" disabled={act.busy || !identifier.trim()}>{act.busy ? "Looking up the paper…" : "Open the desk"}</button></div>
    </form>
  );
}
