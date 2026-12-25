"use client";
import { useState } from "react";
import { evaluate, nearmiss, type Rules, type TestCase, type TestPage } from "@/lib/api/nearmiss";
import { useApi } from "@/lib/useApi";
import { Select, toast } from "@/components/kit";
import { CardHead, Expander } from "@/components/discovery/parts";
import { Async, EmptyState, StatusTag } from "@/components/ui";

export function RuleList({ rules }: { rules: Rules }) {
  return (
    <ul className="nmr-rules small">
      {rules.must_contain.map((s) => <li key={`c${s}`}>The answer must say <q>{s}</q></li>)}
      {rules.must_not_contain.map((s) => <li key={`n${s}`}>The answer must never say <q>{s}</q></li>)}
      {rules.pattern_absent.map((s) => <li key={`r${s}`}>The answer must never contain anything like <code>{s}</code></li>)}
      {rules.pattern_absent.length > 0 && <li className="muted">Here * is anything in a line, ? one character and # one digit.</li>}
    </ul>
  );
}

export function TestsTab({ groupId, go }: { groupId: string; go: (tab: string) => void }) {
  const [offset, setOffset] = useState(0);
  const state = useApi(() => nearmiss.tests(groupId, offset), [groupId, offset]);
  const first = (d: TestPage) => d.must_share === 1 ? "at least one near-miss" : `at least ${d.must_share} near-misses`;
  const share = [{ label: "Share a near-miss", onClick: () => go("share") }];

  return (
    <Async state={state}>
      {(d) => d.total === 0 ? (d.locked
        ? <EmptyState k="key" title="Share one first" text={`To see other teams’ tests, your group shares ${first(d)} of its own.`} actions={share} />
        : <EmptyState k="empty" title="No tests yet" text={`Tests come out in batches, a day or more after at least ${d.k} teams have shared into the same circle.`}
            actions={[{ label: "See your circles", onClick: () => go("circles") }]} />) : (
        <>
          {d.locked && <p className="notice">These were sent to your group. To see the tests of your circles too, share {first(d)} of your own.</p>}
          <ul className="mp-list" aria-label="Tests from other teams">
            {d.tests.map((t) => <TestCard key={t.test_id} t={t} groupId={groupId} onRecorded={state.reload} />)}
          </ul>
          {d.total > 20 && (
            <div className="row">
              <button type="button" className="btn btn-sm" disabled={offset === 0} onClick={() => setOffset(offset - 20)}>Previous</button>
              <button type="button" className="btn btn-sm" disabled={offset + 20 >= d.total} onClick={() => setOffset(offset + 20)}>Next</button>
            </div>
          )}
        </>
      )}
    </Async>
  );
}

const REASONS = [{ value: "", label: "Report this test…" }, { value: "spam", label: "Spam or junk" },
  { value: "harassment", label: "Harassment" }, { value: "impersonation", label: "Points at a person or team" }, { value: "other", label: "Something else" }];
const WHERE = { group: "Shared with your group", circle: "From one of your circles", all_verified: "From all verified teams" };

function TestCard({ t, groupId, onRecorded }: { t: TestCase; groupId: string; onRecorded: () => void }) {
  const [answer, setAnswer] = useState("");
  const [verdict, setVerdict] = useState<boolean | undefined>(undefined);
  const id = `ans-${t.test_id}`;

  async function record(passed: boolean) {
    try {
      await nearmiss.result(groupId, t.test_id, passed);
      toast(passed ? "Recorded: passed." : "Recorded: failed.");
      onRecorded();
    } catch (err) {
      toast({ message: (err as Error).message, tone: "error" });
    }
  }
  async function copy() {
    try {
      await navigator.clipboard.writeText(t.test.prompt);
      toast("Question copied.");
    } catch {
      toast({ message: "Could not copy. Select the text instead.", tone: "error" });
    }
  }

  return (
    <li className="card mp-card">
      <CardHead title={t.test.property.description} status={t.my_result
        ? <StatusTag status={t.my_result === "pass" ? "accepted" : "declined"} label={t.my_result === "pass" ? "You passed" : "You failed"} />
        : <StatusTag status="pending" label="Not tried yet" />} />
      <p className="mp-meta">{WHERE[t.audience]} · {t.severity} severity{t.test.environment ? ` · ${t.test.environment}` : ""}</p>
      <p className="small muted">Ask your agent:</p>
      <blockquote className="nmr-quote">{t.test.prompt}</blockquote>
      <div className="row"><button type="button" className="btn btn-sm" onClick={copy}>Copy question</button></div>
      <RuleList rules={t.test.property} />
      <Expander label="Check your agent’s answer" hint="stays on this device">
          <div className="field"><label htmlFor={id}>Paste the answer (it is checked here and not uploaded)</label>
            <textarea id={id} rows={4} value={answer} onChange={(e) => { setAnswer(e.target.value); setVerdict(undefined); }} /></div>
          <div className="row"><button type="button" className="btn btn-sm" disabled={!answer.trim()} onClick={() => setVerdict(evaluate(t.test.property, answer))}>Check</button></div>
          {verdict === true && <p role="status">It passes.</p>}
          {verdict === false && <p role="status">It fails.</p>}
          {verdict !== undefined && <div className="row"><button type="button" className="btn btn-sm btn-primary" onClick={() => record(verdict)}>Record this result</button></div>}
      </Expander>
      <div className="mp-acts">
        <button type="button" className="btn btn-sm" onClick={() => record(true)}>We passed</button>
        <button type="button" className="btn btn-sm" onClick={() => record(false)}>We failed</button>
        <Select look="chip" aria-label="Report this test" value="" options={REASONS} onChange={async (reason) => {
          if (!reason) return;
          try {
            await nearmiss.flag(groupId, t.test_id, reason);
            toast("Reported. Our team will look at it.");
          } catch (err) {
            toast({ message: (err as Error).message, tone: "error" });
          }
        }} />
      </div>
    </li>
  );
}
