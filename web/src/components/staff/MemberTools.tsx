"use client";
// Staff: tools for one member, by member id. Ban (two staff members), remove a profile photo, mark reputation under
// review, confirm a career stage, and read or reverse reputation credits. Every action asks for a reason where the
// server keeps one, and every call is logged server-side.
import { useState, type FormEvent, type ReactNode } from "react";
import { staffMember, type StaffCredit } from "@/lib/api/staffMember";
import { ApiError } from "@/lib/api/http";
import { needsStaffStepUp } from "@/lib/auth/stepUp";
import { StaffStepUp } from "@/components/StaffStepUp";
import { timeAgo } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { FreezeAccount } from "./FreezeAccount";
import { MemberRepairs } from "./MemberRepairs";

function plain(e: unknown, fallback: string): string {
  if (!(e instanceof ApiError)) return fallback;
  if (e.status === 0) return e.message;
  if (e.status === 404) return /picture/i.test(e.message) ? "This member has no photo to remove." : /credit/i.test(e.message) ? "That credit was already reversed." : "No member with that id.";
  if (e.status === 403) return /admin/i.test(e.message) ? "Only an admin can do this." : "A different staff member must do this one.";
  if (e.status === 409) return "This was already done, or you already proposed it. A different staff member must confirm.";
  if (e.status === 400 && /yourself/i.test(e.message)) return "You cannot do this to your own account.";
  return fallback;
}

export function MemberTools() {
  const [draft, setDraft] = useState("");
  const [userId, setUserId] = useState<string | null>(null);
  function open(e: FormEvent) {
    e.preventDefault();
    setUserId(draft.trim() || null);
  }
  return (
    <div className="stack">
      <form className="card stack" aria-labelledby="mt-h" onSubmit={open}>
        <h2 id="mt-h" className="gh">Member tools</h2>
        <p className="small muted flush">Paste a member id (from a report, a profile link or the log). Nothing happens until you choose an action.</p>
        <div className="field">
          <label htmlFor="mt-id">Member id</label>
          <input id="mt-id" value={draft} onChange={(e) => setDraft(e.target.value)} maxLength={64} autoComplete="off" />
        </div>
        <div className="row"><button type="submit" className="btn btn-sm" disabled={!draft.trim()}>Open tools</button></div>
      </form>
      {userId && <Tools key={userId} userId={userId} />}
      {userId && <FreezeAccount key={`f-${userId}`} userId={userId} />}
      {userId && <MemberRepairs key={`r-${userId}`} userId={userId} />}
    </div>
  );
}

function Row({ title, hint, children }: { title: string; hint: string; children: ReactNode }) {
  return (
    <li className="spread" style={{ gap: 12, alignItems: "flex-start" }}>
      <span><strong>{title}</strong><span className="small muted" style={{ display: "block" }}>{hint}</span></span>
      <span className="row">{children}</span>
    </li>
  );
}

function Tools({ userId }: { userId: string }) {
  const [reason, setReason] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [stepUp, setStepUp] = useState(false);
  const [credits, setCredits] = useState<StaffCredit[] | null>(null);
  async function run(fn: () => Promise<string>, needsReason = true) {
    setMsg(null);
    setErr(null);
    if (needsReason && reason.trim().length < 3) {
      setErr("Write a short reason first. It is kept in the staff log.");
      return;
    }
    try {
      setMsg(await fn());
    } catch (e) {
      if (needsStaffStepUp(e)) setStepUp(true);
      else setErr(plain(e, "Could not do that. Try again."));
    }
  }
  const r = () => reason.trim();
  return (
    <section className="card stack" aria-label={`Tools for member ${userId}`}>
      <p className="small flush">Member <code>{userId}</code></p>
      <div className="field">
        <label htmlFor="mt-reason">Reason (kept in the staff log)</label>
        <input id="mt-reason" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={300} autoComplete="off" />
      </div>
      {stepUp && <StaffStepUp />}
      {msg && <p role="status" className="alert flush">{msg}</p>}
      {err && <p role="alert" className="alert alert-error flush">{err}</p>}
      <ul className="plain stack">
        <Row title="Ban this account" hint="Takes two staff members: you propose, a different one confirms here with the same member id.">
          <ConfirmButton label="Propose or confirm ban" yesLabel="Ban" question="Ban this account on Agora, chat and feed?"
            onConfirm={() => run(async () => ((await staffMember.ban(userId, r())).status === "banned"
              ? "The account is banned." : "Proposed. A different staff member must confirm before the ban applies."))} />
        </Row>
        <Row title="Remove profile photo" hint="Deletes the photo for good. The member keeps their drawn avatar and is told why.">
          <ConfirmButton label="Remove photo" yesLabel="Remove" question="Delete this member's profile photo?"
            onConfirm={() => run(async () => { await staffMember.removePhoto(userId, r()); return "The photo was removed."; })} />
        </Row>
        <Row title="Reputation under review" hint="While on, the member's rank is hidden from others.">
          <button type="button" className="btn btn-sm" onClick={() => void run(async () => { await staffMember.setUnderReview(userId, true); return "Reputation is now under review."; }, false)}>Turn on</button>
          <button type="button" className="btn btn-sm" onClick={() => void run(async () => { await staffMember.setUnderReview(userId, false); return "Review ended."; }, false)}>Turn off</button>
        </Row>
        <Row title="Career stage checked" hint="Marks the career stage on the profile as confirmed by staff.">
          <button type="button" className="btn btn-sm" onClick={() => void run(async () => { await staffMember.setCareerVerified(userId, true); return "Career stage marked as confirmed."; }, false)}>Confirm</button>
          <button type="button" className="btn btn-sm" onClick={() => void run(async () => { await staffMember.setCareerVerified(userId, false); return "Confirmation removed."; }, false)}>Undo</button>
        </Row>
        <Row title="Reputation credits" hint="The last 200 credits. Reverse one that was earned by abuse.">
          <button type="button" className="btn btn-sm" onClick={() => void run(async () => { const c = await staffMember.credits(userId); setCredits(c); return c.length ? `${c.length} credits loaded.` : "This member has no credits."; }, false)}>Show credits</button>
        </Row>
      </ul>
      {credits && credits.length > 0 && (
        <ul className="plain stack" aria-label="Reputation credits" style={{ gap: 6 }}>
          {credits.map((c) => (
            <li key={c.id} className="spread small">
              <span><strong>{c.amount > 0 ? `+${c.amount}` : c.amount}</strong> <code>{c.source_event}</code>{c.reversal && <span className="tag"> reversal</span>}
                {c.created_at && <span className="muted"> · {timeAgo(c.created_at)}</span>}</span>
              {!c.reversal && c.amount > 0 && (
                <button type="button" className="btn btn-sm btn-ghost" aria-label={`Reverse credit ${c.id}`}
                  onClick={() => void run(async () => {
                    const back = await staffMember.reverseCredit(c.id, r());
                    setCredits((cur) => (cur ? [back, ...cur] : cur));
                    return "The credit was reversed.";
                  })}>Reverse</button>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
