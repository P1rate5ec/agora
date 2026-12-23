"use client";
// Staff: does the alpha work? What members may be feeling right now, and how far people get, as ranges of five people.
// Every number is text in a plain table; the bars repeat it and are hidden from screen readers.
import { useState } from "react";
import Link from "next/link";
import { launch, type HealthItem, type HealthKey, type LaunchFigures, type LaunchHealth, type People, type StepKey } from "@/lib/api/launch";
import { download } from "@/lib/browserCrypto";
import { formatDay } from "@/lib/format";
import { timeAgo } from "@/components/ui";
import { StaffStepUp } from "@/components/StaffStepUp";
import { Select } from "@/components/kit";
import { refusalOf, StaffPanel, StaffRow, StaffRows, staffErrorText, useStaffList } from "../staffKit";
import "@/styles/staff.css";

const HEALTH: Record<HealthKey, { one: string; many: string; href: string; link: string; adminOnly?: boolean }> = {
  setup_failed: { one: "account could not be set up", many: "accounts could not be set up", href: "/operations?tab=accounts", link: "Accounts" },
  mail_waiting: { one: "e-mail waits for another try", many: "e-mails wait for another try", href: "/operations?tab=delivery", link: "Delivery", adminOnly: true },
  mail_failed: { one: "e-mail given up in the last 7 days", many: "e-mails given up in the last 7 days", href: "/operations?tab=delivery", link: "Delivery", adminOnly: true },
  invites_undelivered: { one: "invite may not have arrived", many: "invites may not have arrived", href: "/waitlist-staff", link: "Waitlist", adminOnly: true },
  replies_failed: { one: "support reply could not be e-mailed", many: "support replies could not be e-mailed", href: "/support-queue", link: "Support queue" },
  deliveries_dead: { one: "delivery is stuck", many: "deliveries are stuck", href: "/operations?tab=delivery", link: "Delivery", adminOnly: true },
  page_errors: { one: "error page shown in the last 7 days", many: "error pages shown in the last 7 days", href: "/operations?tab=errors", link: "Page errors" },
  reports: { one: "report is open", many: "reports are open", href: "/moderation", link: "Moderation" },
  appeals: { one: "appeal is open", many: "appeals are open", href: "/moderation?tab=appeals", link: "Appeals" },
  tickets: { one: "support ticket waits for staff", many: "support tickets wait for staff", href: "/support-queue", link: "Support queue" },
  privacy: { one: "privacy request waits for staff", many: "privacy requests wait for staff", href: "/support-queue", link: "Support queue" },
  feedback: { one: "feedback message waits for an answer", many: "feedback messages wait for an answer", href: "/support-queue", link: "Support queue" },
};
/** Column heads of the invite weeks: the same steps, short. */
const SHORT: Partial<Record<StepKey, string>> = { invited: "Invited", joined: "Joined", onboarded: "Onboarded", suggestion: "Used a suggestion", sent: "Sent a request",
  accepted: "Accepted", posted: "Posted", week1: "Back week 1", week2: "Back week 2" };
const DAILY: StepKey[] = ["confirmed", "invited", "joined", "onboarded", "suggestion", "sent", "accepted", "posted"];
const EMPTY = "The first figures appear within an hour. After that they are counted once a day.";
const day = (iso: string) => formatDay(`${iso}T12:00:00Z`);

export function LaunchOps({ admin }: { admin: boolean }) {
  const health = useStaffList(launch.health);
  const q = useStaffList(launch.figures);
  const none = (d: LaunchFigures) => !d.last_day;
  return (
    <div className="stack">
      <StaffPanel title="Service health" state={health} note="What members may be running into right now.">
        {(d) => <Health d={d} admin={admin} />}
      </StaffPanel>
      <StaffPanel title="How far people get" state={q} isEmpty={none} empty={EMPTY} actions={q.data?.last_day && <Export />}
        note="All people so far, from records Agora already keeps. Nothing is tracked for this page. Every number of people is a range of five, so no small group can be worked out.">
        {(d) => <Funnel d={d} />}
      </StaffPanel>
      <StaffPanel title="Day by day" state={q} isEmpty={none} empty={EMPTY} note="On which day people did a step for the first time. Days are in UTC.">
        {(d) => <Days d={d} />}
      </StaffPanel>
      <StaffPanel title="By invite week" state={q} isEmpty={(d) => none(d) || d.cohorts.length === 0} empty="No invites went out in the last 12 weeks, or the first count has not run yet."
        note="People grouped by the week their invite was made, and how far they have come since.">
        {(d) => <Cohorts d={d} />}
      </StaffPanel>
    </div>
  );
}

function Health({ d, admin }: { d: LaunchHealth; admin: boolean }) {
  const bad = d.items.filter((i) => i.count > 0);
  return (
    <>
      {d.mail_relay === "none" && <p role="alert" className="alert alert-error flush">No mail server is set, so Agora cannot e-mail anyone.</p>}
      {bad.length === 0 ? <p className="flush" role="status">Nothing is failing and nothing is waiting for staff.</p>
        : <StaffRows label="Service health">{bad.map((i) => <Problem key={i.key} i={i} admin={admin} />)}</StaffRows>}
      <p className="small muted flush">Checked {timeAgo(d.checked_at)}.</p>
    </>
  );
}

function Problem({ i, admin }: { i: HealthItem; admin: boolean }) {
  const h = HEALTH[i.key];
  return (
    <StaffRow title={<><strong>{i.count}</strong> {i.count === 1 ? h.one : h.many}</>} meta={i.oldest_at && <>oldest {timeAgo(i.oldest_at)}</>}
      actions={h.adminOnly && !admin ? <span className="small muted">for an admin</span> : <Link className="btn btn-sm" href={h.href}>{h.link}</Link>} />
  );
}

/** A small bar as long as the low end of the range. It only repeats the text next to it. */
function Bar({ people, max }: { people: People; max: number }) {
  return <span className="lp-bar" aria-hidden="true"><span style={{ width: `${max ? (100 * people.low) / max : 0}%` }} /></span>;
}

function wait(hours: number | null): string {
  if (hours === null) return "Time from joining to the first accepted request: shown once five people have had one.";
  const long = hours >= 48 ? `${Math.round(hours / 24)} days` : hours < 1 ? "less than an hour" : hours === 1 ? "1 hour" : `${hours} hours`;
  return `Half of the people who had a request accepted waited ${long} or less after joining.`;
}

function Funnel({ d }: { d: LaunchFigures }) {
  const max = Math.max(...d.steps.map((s) => s.people.low), 0);
  return (
    <>
      <table className="lp-table">
        <caption className="sr-only">How many people reached each step, up to {day(d.last_day!)}</caption>
        <thead><tr><th scope="col">Step</th><th scope="col">People</th><td className="lp-barcell" /></tr></thead>
        <tbody>
          {d.steps.map((s) => (
            <tr key={s.key}>
              <th scope="row">{s.label}{s.of && <span className="small muted lp-of">of {s.of.text} whose week is over</span>}</th>
              <td className="lp-num">{s.people.text}</td>
              <td className="lp-barcell"><Bar people={s.people} max={max} /></td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="flush">{wait(d.median_hours)}</p>
      <details className="small">
        <summary>What the steps mean</summary>
        <ul>
          <li>Used a suggestion: saved or skipped someone, or asked to connect. Agora does not record who only looked.</li>
          <li>Had a request accepted: a request this person sent.</li>
          <li>Came back: did something above, answered a request or opened a notification 1 to 7 days (week 1) or 7 to 14 days (week 2) after joining. Only people who joined in the last {d.return_days} days.</li>
          <li>Chat is not counted. Agora does not know who wrote a first message without reading the chat, so someone who only chats looks as if they did not come back.</li>
          <li>Staff and AI agents are left out. Someone who deletes their account is gone from the figures the next day.</li>
        </ul>
      </details>
      <p className="small muted flush">Counted up to the end of {day(d.last_day!)}.</p>
    </>
  );
}

function Days({ d }: { d: LaunchFigures }) {
  const [step, setStep] = useState<StepKey>("joined");
  const label = (k: StepKey) => d.steps.find((s) => s.key === k)?.label ?? k;
  const max = Math.max(...d.days.map((x) => x.steps[step]?.low ?? 0), 0);
  return (
    <>
      <div className="field">
        <label htmlFor="lp-step">Step</label>
        <Select id="lp-step" value={step} onChange={(v) => setStep(v as StepKey)} options={DAILY.map((k) => ({ value: k, label: label(k) }))} />
      </div>
      {max === 0 && <p className="small flush" role="status">Fewer than 5 people on every one of these days.</p>}
      <table className="lp-table">
        <caption className="sr-only">{label(step)}, by day</caption>
        <thead><tr><th scope="col">Day</th><th scope="col">People</th><td className="lp-barcell" /></tr></thead>
        <tbody>
          {d.days.map((x) => {
            const people = x.steps[step];
            return people && (
              <tr key={x.start}>
                <th scope="row">{day(x.start)}</th>
                <td className="lp-num">{people.text}</td>
                <td className="lp-barcell"><Bar people={people} max={max} /></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </>
  );
}

function Cohorts({ d }: { d: LaunchFigures }) {
  const steps = Object.keys(SHORT) as StepKey[];
  const max = Math.max(...d.cohorts.map((c) => c.steps.invited?.low ?? 0), 0);
  return (
    <div className="lp-scroll" role="region" aria-label="Invite weeks, scrolls sideways" tabIndex={0}>
      <table className="lp-table lp-wide">
        <caption className="sr-only">How far the people invited in each week have come</caption>
        <thead><tr><th scope="col">Week of</th>{steps.map((k) => <th key={k} scope="col">{SHORT[k]}</th>)}</tr></thead>
        <tbody>
          {d.cohorts.map((c) => (
            <tr key={c.start}>
              <th scope="row">{day(c.start)}</th>
              {steps.map((k) => {
                const people = c.steps[k];
                return <td key={k}>{people ? <>{people.text}<Bar people={people} max={max} /></> : <span className="muted">too early</span>}</td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Export() {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [stepUp, setStepUp] = useState(false);
  async function save() {
    setBusy(true);
    setErr(null);
    setStepUp(false);
    try {
      const { blob, filename } = await launch.exportFile();
      download(blob, filename);
    } catch (e) {
      if (refusalOf(e) === "step_up") setStepUp(true);
      else setErr(staffErrorText(e, "The file could not be made. Try again."));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void save()}>{busy ? "Preparing…" : "Download as CSV"}</button>
      <span className="small muted">Each download is written to the staff log.</span>
      {stepUp && <StaffStepUp />}
      {err && <p role="alert" className="alert alert-error flush">{err}</p>}
    </>
  );
}
