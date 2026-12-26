"use client";
// Staff: is Agora working, what is slow, what is queued, and each newly switched-on feature's first week.
import { staffOps, type FeatureWeek, type HealthState, type ServiceHealth } from "@/lib/api/staffOps";
import { formatDay } from "@/lib/format";
import { timeAgo } from "@/components/ui";
import { StaffPanel, StaffRow, StaffRows, useStaffList, words } from "../staffKit";
import "@/styles/staff.css";

const STATE: Record<HealthState, string> = { ok: "Fine", warn: "Look at this", down: "Broken" };
const OVERALL: Record<HealthState, string> = { ok: "Everything is working.", warn: "Agora is working, but something needs a look.", down: "Something is broken." };
const ms = (v: number | null) => (v === null ? "too few requests" : v > 5000 ? "over 5 s" : `${v} ms or less`);

export function HealthOps() {
  const q = useStaffList(staffOps.health);
  return (
    <div className="stack">
      <StaffPanel title="Health" state={q} note="As this server sees it. The watchdog on the server sends a message when something breaks.">
        {(d) => <Status d={d} />}
      </StaffPanel>
      <StaffPanel title="Slowest pages of the API" state={q} isEmpty={(d) => d.slowest.length === 0} empty="Not enough requests in the last 24 hours to say."
        note="Last 24 hours, addresses with 20 requests or more. 95 in 100 answered within the time shown.">
        {(d) => <Slowest d={d} />}
      </StaffPanel>
      <StaffPanel title="First week of each feature" state={q} isEmpty={(d) => d.features.length === 0} empty="No feature has been switched on in the last 90 days."
        note="Counted for seven days after a feature is switched on or opened to more people. People, reports and opt-outs are ranges of five. Used: opened it. Did something: saved, sent or changed something.">
        {(d) => <Features rows={d.features} />}
      </StaffPanel>
    </div>
  );
}

function Status({ d }: { d: ServiceHealth }) {
  return (
    <>
      <p className={`flush${d.overall === "ok" ? "" : " alert alert-error"}`} role="status">{OVERALL[d.overall]}</p>
      <StaffRows label="Parts of Agora">
        {d.status.map((s) => <StaffRow key={s.key} title={s.label} tags={<span className="tag">{STATE[s.state]}</span>} meta={s.text} />)}
      </StaffRows>
      <p className="small muted flush">
        {d.day.requests} requests in the last 24 hours, 95 in 100 answered in {ms(d.day.p95_ms)}. {d.queues.events_waiting} events and {d.queues.tasks_waiting} tasks waiting. Checked {timeAgo(d.checked_at)}.
      </p>
    </>
  );
}

function Slowest({ d }: { d: ServiceHealth }) {
  return (
    <StaffRows label="Slowest pages of the API">
      {d.slowest.map((r) => (
        <StaffRow key={`${r.method} ${r.route}`} title={<code>{r.method} {r.route}</code>}
          tags={r.p95_ms > d.slow_ms ? <span className="tag">slow</span> : undefined}
          meta={<>{ms(r.p95_ms)} · {r.requests} requests · {r.errors} failed</>} />
      ))}
    </StaffRows>
  );
}

function Features({ rows }: { rows: FeatureWeek[] }) {
  return (
    <StaffRows label="First week of each feature">
      {rows.map(({ module, channel, switched_at, week_over, numbers: n }) => (
        <StaffRow key={module} label={words(module)} title={words(module)} tags={<span className="tag">{channel}</span>}
          meta={<>switched on {formatDay(switched_at)} · {week_over ? "week over" : "still counting"}</>}>
          <dl className="small flush">
            <div className="row"><dt>Used it</dt><dd>{n.used.text}</dd></div>
            <div className="row"><dt>Did something</dt><dd>{n.acted.text}</dd></div>
            <div className="row"><dt>Errors</dt><dd>{n.error_rate === null ? `${n.errors} of ${n.requests} requests` : `${n.error_rate}% of requests`}</dd></div>
            <div className="row"><dt>Speed (95 in 100)</dt><dd>{ms(n.p95_ms)}</dd></div>
            <div className="row"><dt>Reports</dt><dd>{n.reports.text}</dd></div>
            <div className="row"><dt>Turned its notices off</dt><dd>{n.opted_out.text}</dd></div>
          </dl>
        </StaffRow>
      ))}
    </StaffRows>
  );
}
