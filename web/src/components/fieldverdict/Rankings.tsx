"use client";
import { useState } from "react";
import { fieldVerdict, type Leaderboard, type RankedModel } from "@/lib/api/fieldVerdict";
import { formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState } from "@/components/ui";
import { Select } from "@/components/kit";
import { RangeMark } from "../houseexam/parts";
import { fieldName, plural } from "./parts";

const place = (m: RankedModel) => (m.rank_range[0] === m.rank_range[1] ? `${m.rank_range[0]}` : `${m.rank_range[0]} to ${m.rank_range[1]}`);

function Board({ b }: { b: Leaderboard }) {
  if (!b.published) {
    return <EmptyState k="wait" title="Not enough judges yet" text={`A ranking needs ${b.min_voters} judges. In ${fieldName(b.field)} there ${b.voters === 1 ? "is" : "are"} ${b.voters} so far, with ${plural(b.votes, "vote")}.`} />;
  }
  const lo = Math.min(...b.models.map((m) => m.ci[0])), hi = Math.max(...b.models.map((m) => m.ci[1]));
  const pad = Math.max(10, (hi - lo) * 0.05), min = lo - pad, max = hi + pad;
  return (
    <div className="stack">
      <p id="rk-how" className="small muted">
          {plural(b.votes, "blind vote")} from {plural(b.voters, "practitioner")} in {fieldName(b.field)}. The dot is the best estimate, the band where the true score very likely lies. Models whose places overlap cannot be told apart yet.
      </p>
      <table className="ait-table" aria-label={`Ranking in ${fieldName(b.field)}`} aria-describedby="rk-how">
        <thead><tr><th scope="col">Place</th><th scope="col">Model</th><th scope="col" className="wide">Score, with its likely range</th><th scope="col">Votes</th></tr></thead>
        <tbody>
          {b.models.map((m) => (
            <tr key={m.model}>
              <td className="num" data-label="Place">{place(m)}</td>
              <th scope="row">{m.model}<span className="small muted" style={{ display: "block", fontWeight: 400 }}>{m.vendor}</span></th>
              <td className="wide" title={`${m.model}: ${m.rating}, likely ${m.ci[0]} to ${m.ci[1]}`}>
                <RangeMark lo={m.ci[0]} hi={m.ci[1]} at={m.rating} min={min} max={max} />
                <span className="small num">{m.rating} <span className="muted">({m.ci[0]} to {m.ci[1]})</span></span>
              </td>
              <td className="num" data-label="Votes">{m.votes} <span className="small muted">from {plural(m.voters, "judge")}</span></td>
            </tr>
          ))}
        </tbody>
      </table>
      {b.waiting.length > 0 && <p className="small muted">Not ranked yet, too few votes: {b.waiting.join(", ")}.</p>}
      <p className="small muted">1000 is average. A model 100 points ahead is expected to win about 64 of 100 comparisons. These are opinions of verified practitioners about real questions, not a test of facts, and they say nothing about other fields.
        {b.computed_at && ` Worked out ${formatDay(b.computed_at)}; updated once a day.`}</p>
    </div>
  );
}

function OneBoard({ field }: { field: string }) {
  const b = useApi(() => fieldVerdict.board(field), [field]);
  return <Async state={b}>{(d) => <Board b={d} />}</Async>;
}

export function Rankings({ mine }: { mine: string[] }) {
  const list = useApi(() => fieldVerdict.boards(), []);
  const [chosen, setChosen] = useState("");
  return (
    <Async state={list}>
      {(rows) => {
        const best = rows.find((r) => r.published && mine.includes(r.field)) ?? rows.find((r) => r.published) ?? rows[0];
        const field = chosen || best?.field;
        return !field ? <EmptyState k="point" title="No ranking yet" text="The first one appears when enough practitioners in one field have judged." /> : (
          <div className="stack">
            <div className="field"><label htmlFor="rk-f">Field</label><Select id="rk-f" value={field} onChange={setChosen} options={rows.map((r) => ({ value: r.field, label: `${fieldName(r.field)}${r.published ? "" : " (not enough judges yet)"}` }))} /></div>
            <OneBoard field={field} />
          </div>
        );
      }}
    </Async>
  );
}
