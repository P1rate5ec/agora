"use client";
import { useMemo, useState } from "react";
import { houseExam, type Comparison, type ExamDetail, type ExamRun } from "@/lib/api/houseExam";
import { formatDay } from "@/lib/format";
import { useApi, type ApiState } from "@/lib/useApi";
import { Async, EmptyState } from "@/components/ui";
import { Glyph } from "@/components/Glyph";
import { Select } from "@/components/kit";
import { RangeMark, pct, plural, type ExamTab } from "./parts";

const points = (x: number) => `${Math.abs(Math.round(x * 100))} points`;

function headline(c: Comparison): { glyph: "consent" | "refuse" | "wait"; title: string; text: string } {
  const b = c.candidate.model_label, a = c.current.model_label;
  if (c.verdict === "switch") return { glyph: "consent", title: `Switch to ${b}`, text: `It did clearly better than ${a} on your questions.` };
  if (c.verdict === "do_not_switch") return { glyph: "refuse", title: `Stay with ${a}`, text: `${b} did clearly worse on your questions.` };
  if (c.reason === "too_few_items") return { glyph: "wait", title: "Too few questions to say", text: `Both models answered ${plural(c.items_compared, "same question", "same questions")}. A verdict needs at least ${c.min_items}.` };
  return { glyph: "wait", title: "No clear winner", text: "The difference is small enough to be luck. Add more questions if you need an answer." };
}

function ScoreRow({ run, other }: { run: ExamRun; other?: boolean }) {
  return (
    <div><div className="spread"><span>{run.model_label}</span><strong>{run.score === null ? "" : `${pct(run.score)} right`}</strong></div>
      <div className={`ait-bar${other ? " is-other" : ""}`} aria-hidden="true"><div style={{ width: pct(run.score ?? 0) }} /></div></div>
  );
}

function Verdict({ exam, c }: { exam: ExamDetail; c: Comparison }) {
  const h = headline(c), [lo, hi] = c.ci, range = Math.max(0.2, Math.abs(lo), Math.abs(hi));
  const texts = useApi(() => (c.changed.length ? houseExam.answers(exam.id, c.candidate.id, false) : Promise.resolve({ total: 0, items: [] })), [exam.id, c.candidate.id]);
  const text = useMemo(() => new Map((texts.data?.items ?? []).map((x) => [x.item_id, x.content?.question])), [texts.data]);
  const sign = c.mean_diff > 0 ? "better" : c.mean_diff < 0 ? "worse" : "";
  return (
    <div className="stack">
      <section className="card stack" aria-labelledby="cmp-h" role="status">
        <h2 id="cmp-h" className="kit-card-title"><Glyph k={h.glyph} size="md" /> {h.title}</h2>
        <p>{h.text}</p>
        <ScoreRow run={c.current} other /><ScoreRow run={c.candidate} />
        {c.items_compared > 1 && (
          <div>
            <p>{sign ? <>The new model did <strong>{points(c.mean_diff)} {sign}</strong> on average.</> : "On average there is no difference."}{" "}
              <span className="muted">With this few questions the true difference could lie anywhere from {lo < 0 ? `${points(lo)} worse` : `${points(lo)} better`} to {hi < 0 ? `${points(hi)} worse` : `${points(hi)} better`}.</span></p>
            <RangeMark lo={lo} hi={hi} at={c.mean_diff} min={-range} max={range} zero />
            <div className="ait-axis" aria-hidden="true"><span>Worse</span><span>No difference</span><span>Better</span></div>
          </div>
        )}
        <p className="small muted">{plural(c.items_compared, "question")} answered by both. The new model did better on {c.better}, worse on {c.worse}, the same on {c.items_compared - c.better - c.worse}.
          {c.items_left_out > 0 && ` ${plural(c.items_left_out, "question")} only one of them answered ${c.items_left_out === 1 ? "is" : "are"} left out.`}
          {c.verdict !== "inconclusive" && ` A difference this large would come up by luck ${c.p_value < 0.01 ? "less than 1 time" : `about ${plural(Math.round(c.p_value * 100), "time")}`} in 100.`}</p>
        {(c.current.self_reported || c.candidate.self_reported) && <p className="small muted">Some of these marks come from your own server; Agora could not check them.</p>}
      </section>
      {c.changed.length > 0 && (
        <section className="stack" aria-labelledby="chg-h">
          <h2 id="chg-h" className="kit-card-title">Questions where the result changed</h2>
          <ul className="ait-list">
            {c.changed.map((x) => (
              <li key={x.item_id} className="card">
                <p className="ait-text">{text.get(x.item_id) ?? (texts.loading ? "Loading the question…" : "Open the run to read this question.")}</p>
                <p className="small"><Glyph k={x.candidate > x.current ? "consent" : "refuse"} size="sm" /> {x.candidate > x.current ? "Now right, was wrong" : "Now wrong, was right"} <span className="muted">({pct(x.current)} before, {pct(x.candidate)} now)</span></p>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function Result({ exam, current, candidate }: { exam: ExamDetail; current: string; candidate: string }) {
  const cmp = useApi(() => houseExam.compare(exam.id, current, candidate), [exam.id, current, candidate]);
  return <Async state={cmp}>{(c) => <Verdict key={`${current}${candidate}`} exam={exam} c={c} />}</Async>;
}

export function Compare({ exam, runs, go }: { exam: ExamDetail; runs: ApiState<ExamRun[]>; go: (t: ExamTab) => void }) {
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  return (
    <Async state={runs}>
      {(all) => {
        const done = all.filter((r) => r.status === "done");
        if (done.length < 2) return <EmptyState k="middle" title="Two finished runs are needed" text={done.length ? "One is finished. Run the exam with a second model." : "Run the exam with the model you use now, then with a new one."} actions={[{ label: "Go to runs", onClick: () => go("runs") }]} />;
        const newest = done[done.length - 1]!;
        const using = done.filter((r) => r.model_label === exam.current_model).pop();
        const current = a || (using && using.id !== newest.id ? using.id : done[done.length - 2]!.id);
        const candidate = b || (newest.id !== current ? newest.id : done[done.length - 2]!.id);
        const options = [...done].reverse().map((r) => ({ value: r.id, label: `${r.model_label}${r.created_at ? `, ${formatDay(r.created_at)}` : ""}` }));
        return (
          <div className="stack">
            <div className="ait-pair">
              <div className="field"><label htmlFor="cp-a">The model you use now</label><Select id="cp-a" value={current} onChange={setA} options={options} /></div>
              <div className="field"><label htmlFor="cp-b">The new model</label><Select id="cp-b" value={candidate} onChange={setB} options={options} /></div>
            </div>
            {current === candidate ? <p className="alert alert-warning">Choose two different runs.</p> : <Result exam={exam} current={current} candidate={candidate} />}
          </div>
        );
      }}
    </Async>
  );
}
