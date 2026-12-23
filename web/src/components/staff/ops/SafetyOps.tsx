"use client";
// Staff (admins): is every safety rule working, are the chat server's safety settings in place, and the emergency
// switches that pause a part of Agora for everyone.
import { staffOps, type KillSwitch, type SwitchName } from "@/lib/api/staffOps";
import { timeAgo } from "@/components/ui";
import { StaffAction, StaffPanel, StaffRow, StaffRows, useStaffList, words } from "../staffKit";

export function SafetyOps() {
  return <div className="stack"><Switches /><ChatSafetyPanel /><Checks /><Modules /></div>;
}

const SWITCH: Record<SwitchName, { title: string; paused: string }> = {
  agents: { title: "AI agents", paused: "No AI agent can act or answer anywhere in Agora." },
  execution: { title: "Running code", paused: "No code, analysis or sandbox can be started." },
  exports: { title: "Exports", paused: "Nobody can download data, their own account export included." },
  payments: { title: "Payments", paused: "No payment, payout, refund or escrow decision can be made." },
  agent_grants: { title: "New AI permissions", paused: "No member can give an AI agent a new permission." },
  signups: { title: "New members", paused: "Nobody new can join and no invite is sent. Members notice nothing, and invites are not used up." },
};
const switchOf = (s: KillSwitch) => SWITCH[s.name] ?? { title: words(s.name), paused: "This part of Agora is paused." };

function Switches() {
  const q = useStaffList(staffOps.switches);
  return (
    <StaffPanel title="Emergency switches" role="admin" state={q} note="Each one pauses a part of Agora for every member at once. All admins are told when one changes.">
      {(d) => (
        <StaffRows label="Emergency switches">
          {d.map((s) => {
            const w = switchOf(s);
            return (
              <StaffRow key={s.name} label={w.title} title={<strong>{w.title}</strong>}
                tags={<span className={s.on ? "tag tag-accent" : "tag"}>{s.on ? "paused" : "running"}</span>}
                meta={<>{s.on ? w.paused : `When paused: ${w.paused.charAt(0).toLowerCase()}${w.paused.slice(1)}`}{s.set_at && <> Last changed {timeAgo(s.set_at)}: {s.reason || "no reason given"}.</>}</>}
                actions={s.env_forced
                  ? <span className="small muted">Held by the server&apos;s settings</span>
                  : s.on
                    ? <StaffAction label="Resume" name={`Resume ${w.title}`} title={`Resume: ${w.title}?`} confirm="Resume" reason primary
                        effect={<p>{w.title} works again for every member at once. All admins are told.</p>}
                        run={async (v) => { await staffOps.setSwitch(s.name, false, v.reason!); return `${w.title}: running again.`; }} onDone={q.reload} />
                    : <StaffAction label="Pause" name={`Pause ${w.title}`} title={`Pause: ${w.title}?`} confirm="Pause for everyone" reason danger
                        effect={<p><strong>{w.paused}</strong> This starts at once, for every member, until an admin resumes it. All admins are told.</p>}
                        run={async (v) => { await staffOps.setSwitch(s.name, true, v.reason!); return `${w.title}: paused for everyone.`; }} onDone={q.reload} />} />
            );
          })}
        </StaffRows>
      )}
    </StaffPanel>
  );
}

const CHAT_STATE = { ok: "All safety settings are in place.", open: "Some safety settings are open.", unreachable: "The chat server did not answer.", not_applicable: "No chat server is connected here." } as const;

function ChatSafetyPanel() {
  const q = useStaffList(staffOps.chatSafety);
  return (
    <StaffPanel title="Chat safety settings" role="admin" state={q} note="Who may write first, who may join, who may make channels. Checked live on the chat server."
      actions={q.data && !q.data.ok && (
        <StaffAction label="Apply safety settings" title="Apply the safety settings?" confirm="Apply" primary
          effect={<p>Agora sets the chat server back to its safe values: only Agora itself can start private conversations, let people in and make channels there. Messages and members are not touched.</p>}
          run={async () => ((await staffOps.applyChatSafety()).ok ? "The safety settings are in place." : "Applied, but the chat server still reports a problem. See the list.")} onDone={q.reload} />
      )}>
      {(d) => (
        <>
          <p className="flush" role="status"><span className={d.ok ? "tag" : "tag tag-accent"}>{d.ok ? "ok" : "needs attention"}</span> {CHAT_STATE[d.status] ?? words(d.status)}</p>
          {d.problems.length > 0 && <ul className="small" aria-label="Open settings">{d.problems.map((p) => <li key={p}>{words(p)}</li>)}</ul>}
          {d.warnings.length > 0 && <ul className="small muted" aria-label="Warnings">{d.warnings.map((p) => <li key={p}>{words(p)}</li>)}</ul>}
        </>
      )}
    </StaffPanel>
  );
}

function Checks() {
  const q = useStaffList(staffOps.safetyChecks);
  return (
    <StaffPanel title="Safety checks that failed" role="admin" state={q} isEmpty={(d) => d.total === 0} empty="Every block, age and visibility check could be answered."
      note="When Agora cannot tell whether a block, age or visibility rule allows something, it refuses. A growing number means a service behind the rule is failing. Counted since this server process started.">
      {(d) => (
        <StaffRows label="Failed safety checks">
          {d.checks.map((c) => <StaffRow key={c.check} title={<code>{c.check}</code>} meta={<>last {timeAgo(c.last_at)} · first {timeAgo(c.first_at)}</>}
            actions={<strong aria-label={`${c.count} times`}>{c.count}</strong>} />)}
        </StaffRows>
      )}
    </StaffPanel>
  );
}

function Modules() {
  const q = useStaffList(staffOps.release);
  return (
    <StaffPanel title="This release" role="admin" state={q} note="What is switched on. Read only: it changes when a new version is deployed.">
      {(d) => {
        const failed = Object.keys(d.failed_modules);
        const off = d.modules.filter((m) => !m.running);
        return (
          <>
            <p className="flush">{failed.length === 0 ? "Every part started." : <strong>{failed.length} did not start: {failed.join(", ")}. The server log has the cause.</strong>}
              {" "}Version <code>{d.commit_sha?.slice(0, 10) || "unknown"}</code>, {d.env}. Payments are {d.payments_activated ? "on" : "off"}.</p>
            {d.problems.length > 0 && <ul className="small" aria-label="Problems">{d.problems.map((x) => <li key={x}>{x}</li>)}</ul>}
            {d.warnings.length > 0 && <details><summary className="small">{d.warnings.length} {d.warnings.length === 1 ? "warning" : "warnings"}</summary><ul className="small muted">{d.warnings.map((x) => <li key={x}>{x}</li>)}</ul></details>}
            <details><summary className="small">{d.enabled.length} of {d.modules.length} parts switched on</summary>
              <p className="small">{d.enabled.join(", ")}</p>
              {off.length > 0 && <ul className="small muted" aria-label="Switched off">{off.map((m) => <li key={m.name}>{m.name}{m.reason && `: ${m.reason}`}</li>)}</ul>}</details>
          </>
        );
      }}
    </StaffPanel>
  );
}
