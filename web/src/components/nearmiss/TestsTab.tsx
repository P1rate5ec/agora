"use client";
import { useState } from "react";
import { evaluate, nearmiss, type Rules, type TestCase } from "@/lib/api/nearmiss";
import { ApiError } from "@/lib/api/http";
import { useApi } from "@/lib/useApi";
import { Select, toast } from "@/components/kit";
import { Async, EmptyState, StatusTag } from "@/components/ui";

export function RuleList({ rules }: { rules: Rules }) {
  return (
    <ul className="nmr-rules small">
      {rules.must_contain.map((s) => <li key={`c${s}`}>The answer must say <q>{s}</q></li>)}
      {rules.must_not_contain.map((s) => <li key={`n${s}`}>The answer must never say <q>{s}</q></li>)}
      {rules.regex_absent.map((s) => <li key={`r${s}`}>Nothing in the answer may match the pattern <code>{s}</code></li>)}
    </ul>
  );
}

export function TestsTab({ groupId, go }: { groupId: string; go: (tab: string) => void }) {
  const [offset, setOffset] = useState(0);
  const [locked, setLocked] = useState("");
  const state = useApi(async () => {
    try {
      setLocked("");
      return await nearmiss.tests(groupId, offset);
    } catch (err) {
      if (!(err instanceof ApiError) || err.status !== 403) throw err;
      setLocked(err.message);
      return { tests: [], total: 0, k: 3 };
    }
  }, [groupId, offset]);

  return (
    <Async state={state} empty={(d) => d.total === 0} emptyState={locked
      ? <EmptyState k="key" title="Share one first" text="To see other teams’ tests, your group shares at least one near-miss of its own."
          actions={[{ label: "Share a near-miss", onClick: () => go("share") }]} />
      : <EmptyState k="empty" title="No tests yet" text="Tests appear in batches, a day or more after at least three teams have shared into the same circle." />}>
      {(d) => (
        <>
          <ul className="nmr-list" aria-label="Tests from other teams">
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
  const [verdict, setVerdict] = useState<boolean | null | undefined>(undefined);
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
    <li className="card stack">
      <div className="row">
        <h3 className="nmr-title">{t.test.property.description}</h3>
        <span className="tag">{t.severity} severity</span>
        {t.my_result && <StatusTag status={t.my_result === "pass" ? "accepted" : "declined"} label={t.my_result === "pass" ? "You passed" : "You failed"} />}
      </div>
      <p className="small muted">{WHERE[t.audience]}{t.test.environment ? ` · ${t.test.environment}` : ""}</p>
      <p className="small muted">Ask your agent:</p>
      <blockquote className="nmr-quote">{t.test.prompt}</blockquote>
      <div className="row"><button type="button" className="btn btn-sm" onClick={copy}>Copy question</button></div>
      <RuleList rules={t.test.property} />
      <details>
        <summary>Check your agent’s answer</summary>
        <div className="stack">
          <div className="field"><label htmlFor={id}>Paste the answer (it is checked here and not uploaded)</label>
            <textarea id={id} rows={4} value={answer} onChange={(e) => { setAnswer(e.target.value); setVerdict(undefined); }} /></div>
          <div className="row"><button type="button" className="btn btn-sm" disabled={!answer.trim()} onClick={() => setVerdict(evaluate(t.test.property, answer))}>Check</button></div>
          {verdict === true && <p role="status">It passes.</p>}
          {verdict === false && <p role="status">It fails.</p>}
          {verdict === null && <p role="status">This pattern cannot be checked here: decide by reading the answer.</p>}
          {typeof verdict === "boolean" && <div className="row"><button type="button" className="btn btn-sm btn-primary" onClick={() => record(verdict)}>Record this result</button></div>}
        </div>
      </details>
      <div className="row">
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
