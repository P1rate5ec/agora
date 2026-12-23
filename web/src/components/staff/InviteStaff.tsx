"use client";
// Staff: let people in from the waitlist. Counts and shortened addresses only; a code is never shown again after a
// hand-over link was made. Every e-mail is sent by the worker, about a minute after the button.
import { useState, type FormEvent, type ReactNode } from "react";
import Link from "next/link";
import { invitesAdmin, type Invite, type InviteOverview, type InvitePreview, type InviteStatus, type HeldReason } from "@/lib/api/invitesAdmin";
import { ApiError } from "@/lib/api/http";
import { needsStaffStepUp } from "@/lib/auth/stepUp";
import { useApi } from "@/lib/useApi";
import { ConfirmButton } from "@/components/Confirm";
import { StaffStepUp } from "@/components/StaffStepUp";
import { timeAgo } from "@/components/ui";
import { EmptyState, ErrorState, Select, Skeleton } from "@/components/kit";
import "@/styles/staff.css";

const MIN_REASON = 10;
const LABEL: Record<InviteStatus, string> = { invited: "Invited", joined: "Joined", expired: "Expired", waiting: "Waiting to be sent",
  unsure: "May not have arrived", refused: "Refused by their mail server", revoked: "Withdrawn" };
const ORDER: InviteStatus[] = ["waiting", "invited", "joined", "expired", "unsure", "refused", "revoked"];
const HELD: Record<HeldReason, string> = { email: "Invites are not going out: the sender details or the e-mail relay are not set up.",
  paused: "Invites are not going out while new members are paused.", full: "Invites are not going out while Agora is full.",
  held_by_staff: "Staff put waitlist e-mails on hold, invites too. They go out once someone starts sending again under Confirmation e-mails.",
  refusals: "Too many addresses were refused today, so nothing more goes out until tomorrow.",
  daily_budget: "Today’s e-mail budget is used up. The rest go out tomorrow.",
  hourly_budget: "This hour’s e-mail budget is used up. The rest go out within the next hour." };
const words = (k: string) => k.replace(/_/g, " ");
const people = (n: number) => `${n} ${n === 1 ? "person" : "people"}`;

/** One staff action: busy, the message it ends with, and the "confirm it is you" step. */
function useAction(onDone: () => void) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<ReactNode>(null);
  const [err, setErr] = useState<string | null>(null);
  const [stepUp, setStepUp] = useState(false);
  async function run(fn: () => Promise<ReactNode>, reload = true) {
    setBusy(true);
    setErr(null);
    setMsg(null);
    setStepUp(false);
    try {
      setMsg(await fn());
      if (reload) onDone();
    } catch (e) {
      if (needsStaffStepUp(e)) setStepUp(true);
      else setErr(e instanceof ApiError && e.status === 403 ? "Only admins can do this." : e instanceof ApiError ? e.message : "That did not work. Try again.");
    } finally {
      setBusy(false);
    }
  }
  const out = (
    <>
      {stepUp && <StaffStepUp />}
      <div role="status">{msg && <div className="alert">{msg}</div>}</div>
      {err && <p role="alert" className="alert alert-error flush">{err}</p>}
    </>
  );
  return { busy, run, out, fail: (m: string) => { setMsg(null); setErr(m); } };
}

function Reason({ id, value, onChange, hint }: { id: string; value: string; onChange: (v: string) => void; hint: string }) {
  return (
    <div className="field">
      <label htmlFor={id}>Reason (kept in the staff log)</label>
      <input id={id} type="text" value={value} onChange={(e) => onChange(e.target.value)} maxLength={500} autoComplete="off" aria-describedby={`${id}-h`} />
      <p id={`${id}-h`} className="small muted flush">At least {MIN_REASON} characters: {hint}</p>
    </div>
  );
}
const shortReason = (r: string) => (r.trim().length < MIN_REASON ? `Write a reason of at least ${MIN_REASON} characters.` : null);

export function InviteStaff() {
  const [status, setStatus] = useState<InviteStatus | "">("");
  const [limit, setLimit] = useState(50);
  const q = useApi(() => invitesAdmin.overview(status || undefined, limit), [status, limit]);
  if (q.error && !q.data) return <ErrorState message="Could not load the invites." onRetry={q.reload} />;
  if (!q.data) return <Skeleton variant="card" count={2} label="Loading invites" />;
  const d = q.data;
  return (
    <>
      <Overview d={d} onReload={q.reload} />
      <BatchForm d={d} onDone={q.reload} />
      <OneForm onDone={q.reload} />
      <section className="card stack" aria-labelledby="iv-list-h" aria-busy={q.isFetching}>
        <div className="spread">
          <h2 id="iv-list-h" className="gh">All invites</h2>
          <Select look="chip" aria-label="Show invites" value={status} onChange={(v) => { setStatus(v as InviteStatus | ""); setLimit(50); }}
            options={[{ value: "", label: "All" }, ...ORDER.map((s) => ({ value: s, label: `${LABEL[s]} (${d.counts[s]})`, text: LABEL[s] }))]} />
        </div>
        {d.items.length === 0 ? <EmptyState glyph="person" title={status ? "None like this" : "Nobody is invited yet"} text={status ? "Choose another kind above." : "Invite people from the waitlist above."} />
          : <ul className="plain" aria-label="Invites">{d.items.map((i) => <Row key={i.id} i={i} onDone={q.reload} />)}</ul>}
        {d.items.length === limit && limit < 200 && <div className="row"><button type="button" className="btn btn-sm" onClick={() => setLimit(200)}>Show more</button></div>}
      </section>
    </>
  );
}

function Overview({ d, onReload }: { d: InviteOverview; onReload: () => void }) {
  const a = d.admission;
  const state = a ? { open: "Open to everyone", invite_only: "Invite-only", paused: "New members paused", full: "Full" }[a.state] : null;
  return (
    <section className="card stack" aria-labelledby="iv-h">
      <div className="spread">
        <h2 id="iv-h" className="gh">Letting people in</h2>
        <button type="button" className="btn btn-sm btn-ghost" onClick={onReload}>Refresh<span className="sr-only"> invites</span></button>
      </div>
      {a && (
        <>
          <p className="row flush"><span className={a.state === "open" || a.state === "invite_only" ? "tag tag-accent" : "tag"}>{state}</span>
            {d.email === "fake" && <span className="tag">E-mail is not being sent (test sender)</span>}</p>
          <p className="flush">{people(a.members)} {a.members === 1 ? "has" : "have"} joined{a.member_limit !== null && a.places_left !== null ? `, ${a.places_left} of ${a.member_limit} places left` : ""}.
            {a.state === "open" && " Nobody needs an invite right now."}
            {a.paused_by_switch && <> The “New members” switch in <Link href="/operations">Operations</Link> is on.</>}</p>
          {a.problems.length > 0 && <div role="alert" className="alert alert-error"><p className="flush">Settings to fix:</p><ul>{a.problems.map((p) => <li key={p}>{p}</li>)}</ul></div>}
        </>
      )}
      {d.held && (
        <div role="alert" className="alert alert-error"><p className="flush">{HELD[d.held] ?? "Invites are not going out right now."}</p>
          {d.held === "email" && d.problems.length > 0 && <ul>{d.problems.map((p) => <li key={p}>{p}</li>)}</ul>}</div>
      )}
      <ul className="plain" aria-label="Invite totals">
        {ORDER.filter((s) => d.counts[s] > 0 || s === "invited" || s === "joined" || s === "expired")
          .map((s) => <li key={s} className="spread"><span>{LABEL[s]}</span><strong>{d.counts[s]}</strong></li>)}
      </ul>
    </section>
  );
}

function BatchForm({ d, onDone }: { d: InviteOverview; onDone: () => void }) {
  const [field, setField] = useState("");
  const [count, setCount] = useState("10");
  const [reason, setReason] = useState("");
  const [preview, setPreview] = useState<InvitePreview | null>(null);
  const act = useAction(onDone);
  const total = Object.values(d.eligible_by_field).reduce((a, b) => a + b, 0);
  const n = Number(count);
  const change = (fn: () => void) => { fn(); setPreview(null); };
  function look(e: FormEvent) {
    e.preventDefault();
    if (!Number.isInteger(n) || n < 1 || n > d.max_batch) return act.fail(`Enter a number from 1 to ${d.max_batch}.`);
    const short = shortReason(reason);
    if (short) return act.fail(short);
    void act.run(async () => { setPreview(await invitesAdmin.preview(n, field)); return null; }, false);
  }
  const send = () => void act.run(async () => {
    const { queued } = await invitesAdmin.batch(n, field, reason.trim());
    setPreview(null);
    setReason("");
    return queued ? `${people(queued)} will get an invite e-mail in the next few minutes.` : "Nobody was left to invite. Nothing was sent.";
  });
  const tight = preview && preview.places_left !== null && preview.will_invite + preview.open_invites > preview.places_left;
  return (
    <form className="card stack" aria-labelledby="iv-batch-h" onSubmit={look} noValidate>
      <h2 id="iv-batch-h" className="gh">Invite from the waitlist</h2>
      <p className="small muted flush">The people who confirmed first are invited first. {total === 0 ? "Everyone confirmed has been invited." : `${people(total)} confirmed and not invited yet.`} Each invite works once, for {d.invite_days} days.</p>
      <div className="field">
        <label htmlFor="iv-field">Field of research</label>
        <Select id="iv-field" value={field} onChange={(v) => change(() => setField(v))}
          options={[{ value: "", label: `All fields (${total})` }, ...Object.entries(d.eligible_by_field).filter(([, v]) => v > 0).map(([k, v]) => ({ value: k, label: `${words(k)} (${v})` }))]} />
      </div>
      <div className="field">
        <label htmlFor="iv-count">How many people</label>
        <input id="iv-count" type="number" inputMode="numeric" min={1} max={d.max_batch} value={count} onChange={(e) => change(() => setCount(e.target.value))} />
      </div>
      <Reason id="iv-batch-reason" value={reason} onChange={setReason} hint="for example which group this is." />
      {preview && (
        <div className="alert" role="status">
          <p className="flush">{preview.will_invite === 0 ? "Nobody to invite with this choice." : <><strong>{people(preview.will_invite)}</strong> will get an invite e-mail ({preview.eligible} could be invited).</>}</p>
          {tight && <p className="flush">Careful: with the {preview.open_invites} invites still open, that is more than the {preview.places_left} places left. The last ones will read that Agora is full.</p>}
        </div>
      )}
      {act.out}
      <div className="row">
        {preview && preview.will_invite > 0
          ? <button type="button" className="btn btn-sm btn-primary" disabled={act.busy} onClick={send}>{act.busy ? "Inviting…" : `Invite ${people(preview.will_invite)}`}</button>
          : <button type="submit" className="btn btn-sm" disabled={act.busy || total === 0}>{act.busy ? "Counting…" : "See who gets one"}</button>}
        {preview && <button type="button" className="btn btn-sm btn-ghost" onClick={() => setPreview(null)}>Change</button>}
      </div>
    </form>
  );
}

function OneForm({ onDone }: { onDone: () => void }) {
  const [email, setEmail] = useState("");
  const [reason, setReason] = useState("");
  const [link, setLink] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const act = useAction(onDone);
  function send(e: FormEvent) {
    e.preventDefault();
    setLink(null);
    if (!/^\S+@\S+\.\S+$/.test(email.trim())) return act.fail("Enter the e-mail address to invite.");
    const short = shortReason(reason);
    if (short) return act.fail(short);
    void act.run(async () => {
      const r = await invitesAdmin.one(email.trim(), reason.trim());
      if (r.result === "queued") { setEmail(""); setReason(""); return "The invite goes out in the next few minutes."; }
      if (r.result === "member") return "This person is already a member. Nothing was sent.";
      return `This person was invited before (${r.invite ? LABEL[r.invite.status].toLowerCase() : "see the list"}). Find ${r.invite?.address ?? "them"} in the list below to send it again.`;
    });
  }
  function make() {
    const short = shortReason(reason);
    if (short) return act.fail(short);
    setCopied(false);
    void act.run(async () => { setLink((await invitesAdmin.link(reason.trim())).url); setReason(""); return null; });
  }
  async function copy() {
    try { await navigator.clipboard.writeText(link!); setCopied(true); } catch { document.getElementById("iv-link")?.focus(); }
  }
  return (
    <form className="card stack" aria-labelledby="iv-one-h" onSubmit={send} noValidate>
      <h2 id="iv-one-h" className="gh">Invite one person</h2>
      <p className="small muted flush">Agora only e-mails confirmed waitlist addresses. For anyone else, make a link and send it to them yourself.</p>
      <div className="field">
        <label htmlFor="iv-one-email">Waitlist e-mail address</label>
        <input id="iv-one-email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} maxLength={320} autoComplete="off" />
      </div>
      <Reason id="iv-one-reason" value={reason} onChange={setReason} hint="say who it is for and why." />
      {link && (
        <div className="field">
          <label htmlFor="iv-link">Invite link (shown only now)</label>
          <input id="iv-link" type="text" readOnly value={link} onFocus={(e) => e.target.select()} />
          <div className="row"><button type="button" className="btn btn-sm" onClick={() => void copy()}>Copy link</button><span role="status" className="small">{copied ? "Copied." : ""}</span></div>
        </div>
      )}
      {act.out}
      <div className="row">
        <button type="submit" className="btn btn-sm btn-primary" disabled={act.busy}>{act.busy ? "One moment…" : "E-mail an invite"}</button>
        <button type="button" className="btn btn-sm" disabled={act.busy} onClick={make}>Make a link instead</button>
      </div>
    </form>
  );
}

function Row({ i, onDone }: { i: Invite; onDone: () => void }) {
  const act = useAction(onDone);
  const who = i.address ?? (i.kind === "link" ? "Hand-over link" : "Left the waitlist");
  const when = i.joined_at ? `joined ${timeAgo(i.joined_at)}` : i.sent_at ? `sent ${timeAgo(i.sent_at)}` : `made ${timeAgo(i.created_at)}`;
  const until = i.status === "invited" && i.expires_at ? `, until ${new Date(i.expires_at).toLocaleDateString("en-CA", { month: "short", day: "numeric" })}` : "";
  const again = i.kind === "email" && i.address !== null && ["invited", "expired", "unsure", "refused", "revoked"].includes(i.status);
  return (
    <li className="stack iv-row">
      <div className="spread">
        <span className="iv-who"><strong>{who}</strong><span className="small muted">{when}{until}</span></span>
        <span className={i.status === "joined" ? "tag tag-accent" : "tag"}>{LABEL[i.status]}</span>
      </div>
      {(again || ["waiting", "invited", "unsure"].includes(i.status)) && (
        <div className="row" role="group" aria-label={`Actions for ${who}`}>
          {again && <ConfirmButton danger={false} label="Send again" question="Send a new link? The old one stops working." yesLabel="Yes, send"
            onConfirm={() => act.run(async () => { await invitesAdmin.resend(i.id); return null; })} />}
          {["waiting", "invited", "unsure"].includes(i.status) && <ConfirmButton label="Withdraw" question="Stop this invite from working?" yesLabel="Yes, withdraw"
            onConfirm={() => act.run(async () => { await invitesAdmin.revoke(i.id); return null; })} />}
        </div>
      )}
      {act.out}
    </li>
  );
}
