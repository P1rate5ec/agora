"use client";
// Turning AI on, what it may know (in words), what it may do, how thorough it is, and how much was used.
import Link from "next/link";
import { useState } from "react";
import { agents } from "@/lib/api";
import { fieldWords, type AiSettings, type PlainUsage } from "@/lib/api/agents";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { SwitchRow } from "@/components/kit";
import { Select } from "@/components/kit/Select";
import { formatAbsolute } from "@/lib/format";
import { Card, Outcome, useRun } from "./shared";

const TIERS = [{ value: "fast", label: "Quick" }, { value: "standard", label: "Normal" }, { value: "deep", label: "Thorough (uses more allowance)" }];

export function AiSwitches({ onChange }: { onChange: () => void }) {
  const settings = useApi(() => agents.settings());
  return <Async state={settings}>{(s) => <Form initial={s} onChange={onChange} />}</Async>;
}

function Form({ initial, onChange }: { initial: AiSettings; onChange: () => void }) {
  const [s, setS] = useState(initial);
  const { busy, error, done, run } = useRun();
  const change = (patch: Partial<AiSettings>, message: string) =>
    run(async () => { setS(await agents.update(patch)); onChange(); }, message);
  const shared = s.shared_fields ?? [];
  return (
    <Card title="Your AI">
      <SwitchRow label="Turn AI on for me" hint="Off until you turn it on. It never sends anything in your name without your approval." checked={s.ai_opt_in} disabled={busy}
        onChange={(e) => void change({ ai_opt_in: e.target.checked },
          e.target.checked ? "AI is on." : "AI is off. Drafts waiting from your assistant were cancelled and it forgot what it remembered.")} />
      <div className="small">
        <p className="flush"><strong>What it may know about you</strong></p>
        <ul>
          <li>{shared.length ? `From your profile: ${fieldWords(shared).join(", ")}.` : "Nothing from your profile."}</li>
          <li>Messages in groups that allow AI, written while AI was allowed there.</li>
          <li>It never reads your direct messages, and never groups set to humans only.</li>
        </ul>
        <p className="flush">You choose which profile fields it may use on <Link href="/profile/edit">your profile</Link>.</p>
      </div>
      {s.ai_opt_in && (
        <>
          <SwitchRow label="Let others' assistants compare notes with mine" hint="A short exchange between assistants to see whether a talk would be useful. You read it too." checked={s.allow_prescreen} disabled={busy}
            onChange={(e) => void change({ allow_prescreen: e.target.checked }, "Saved.")} />
          <SwitchRow label="Let people ask my assistant into study rooms" hint="You are still asked each time." checked={s.allow_rooms} disabled={busy}
            onChange={(e) => void change({ allow_rooms: e.target.checked }, "Saved.")} />
          {(s.tier_choices?.length ?? 0) > 0 && (
            <details className="small">
              <summary>How thorough it is</summary>
              <div className="stack">
                {s.tier_choices!.map((c) => (
                  <div key={c.key} className="field">
                    <label htmlFor={`tier-${c.key}`}>{c.label}</label>
                    <Select id={`tier-${c.key}`} value={s.tiers[c.key] ?? c.tier} options={TIERS} disabled={busy}
                      onChange={(v) => void change({ tiers: { ...s.tiers, [c.key]: v as "fast" | "standard" | "deep" } }, "Saved.")} />
                  </div>
                ))}
              </div>
            </details>
          )}
        </>
      )}
      <Outcome error={error} done={done} />
    </Card>
  );
}

export function UsageBars({ usage }: { usage: PlainUsage }) {
  return (
    <div className="stack small">
      <p className="flush">{usage.text}</p>
      <label>Today: {usage.today_percent}% of your allowance <progress max={100} value={usage.today_percent} /></label>
      <label>This month: {usage.month_percent}% <progress max={100} value={usage.month_percent} /></label>
      <p className="muted flush">{usage.today_requests} requests today{usage.resets_at ? `. Today's allowance resets ${formatAbsolute(usage.resets_at)}.` : "."}</p>
    </div>
  );
}

export function ActivityLog() {
  const log = useApi(() => agents.activity());
  return (
    <Card title="What your AI did" note="Every action is logged. Message text is never kept in this log.">
      <Async state={log} empty={(d) => d.length === 0}>
        {(rows) => (
          <ul className="plain stack small">
            {rows.slice(0, 50).map((r, i) => (
              <li key={i} className="spread">
                <span>{r.action_label}{r.agent_name ? ` (${r.agent_name})` : ""}{r.group_name ? ` in ${r.group_name}` : ""}</span>
                <span className="muted">{formatAbsolute(r.at)}</span>
              </li>
            ))}
          </ul>
        )}
      </Async>
    </Card>
  );
}
