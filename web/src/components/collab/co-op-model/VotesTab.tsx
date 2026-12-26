"use client";
import { ConfirmButton } from "@/components/Confirm";
import { Async, EmptyState, StatusTag } from "@/components/ui";
import { formatDate, formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import type { TabProps } from "./CoopView";
import { coops, type Choice, type Decision, type PlaceKind, type Rulebook } from "./client";
import { LIST, Part, Problem, RulesView, useAction } from "./parts";
import { DECISION_WORD, PLACES, groupName, money, mySeat, ruleLines, sentence } from "./words";
import { ReportContent } from "@/components/ReportContent";

const CHOICE: Record<Choice, string> = { yes: "yes", no: "no", abstain: "no opinion" };

export function VotesTab({ coop, changed }: TabProps) {
  const state = useApi(() => coops.decisions(coop.id), [coop.id]);
  const after = () => { state.reload(); changed(); };
  return (
    <Async state={state} empty={(d) => !d.length} emptyState={<EmptyState title="No votes yet"
      text="Votes start where they belong: training rounds under Training, releases and licences under Models, new groups and rule changes under Groups." />}>
      {(rows) => {
        const open = rows.filter((d) => d.status === "open");
        const past = rows.filter((d) => d.status !== "open");
        return (
          <div className="stack">
            <Part title="Open votes">
              {open.length ? <ul className="stack" style={LIST}>{open.map((d) => <Vote key={d.id} d={d} coop={coop} after={after} />)}</ul> : <p className="muted">No vote is open.</p>}
            </Part>
            {past.length > 0 && <Part title="Earlier votes"><ul className="stack" style={LIST}>{past.map((d) => <Vote key={d.id} d={d} coop={coop} after={after} />)}</ul></Part>}
          </div>
        );
      }}
    </Async>
  );
}

function Vote({ d, coop, after }: { d: Decision; coop: TabProps["coop"]; after: () => void }) {
  const { busy, error, act } = useAction(after);
  const mine = mySeat(coop)?.group_id === d.group_id;
  const vote = (c: Choice) => act(() => coops.vote(d.proposal_id, c));
  return (
    <li className="card stack">
      <div className="spread"><h3 style={{ overflowWrap: "anywhere" }}>{d.title}</h3><StatusTag status={d.status} label={DECISION_WORD[d.status]} /></div>
      <div><ReportContent surface="coopmodel:decision" id={d.id} what="this proposal" /></div>
      <p className="small muted">
        Asked by {groupName(coop, d.group_id)} on {formatDay(d.created_at)}.
        {d.status === "open" && d.closes_at ? ` Ends ${formatDate(d.closes_at)}.` : ""}
        {d.status === "open" ? (d.needs_every_group ? " Every group must say yes." : coop.rulebook.voting_weights === "contribution" ? " Votes count by checked records." : " Every group has one vote.") : ""}
      </p>
      <What d={d} coop={coop} />
      {d.outcome && <p className="small">{sentence(d.outcome)}</p>}
      {d.tally && <p className="small muted">{d.tally.yes ?? 0} yes, {d.tally.no ?? 0} no, {d.tally.abstain ?? 0} no opinion</p>}
      {d.my_vote && <p className="small">You voted {CHOICE[d.my_vote]}.</p>}
      <Problem text={error} />
      {d.can_vote && (
        <div className="row" role="group" aria-label={`Your vote on ${d.title}`}>
          <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void vote("yes")}>Vote yes</button>
          <button type="button" className="btn" disabled={busy} onClick={() => void vote("no")}>Vote no</button>
          <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => void vote("abstain")}>No opinion</button>
        </div>
      )}
      {mine && d.status === "open" && <div><ConfirmButton label="Take this vote back" question="Take this vote back? It will have no effect." yesLabel="Take it back"
        onConfirm={async () => { await act(() => coops.takeBack(coop.id, d.id)); }} /></div>}
    </li>
  );
}

/** What exactly is voted on, in words. */
function What({ d, coop }: { d: Decision; coop: TabProps["coop"] }) {
  const p = d.payload;
  if (d.action === "start_round") {
    const kind = (p.location as { kind?: PlaceKind } | undefined)?.kind;
    const n = d.contribution_ids.length;
    return <p className="small">Trains {kind ? `in: ${PLACES[kind].label}` : ""} with {n} checked {n === 1 ? "dataset" : "datasets"}. Data withdrawn before the vote ends is left out.</p>;
  }
  if (d.action === "license_outsider") return <p className="small" style={{ overflowWrap: "anywhere" }}><strong>Terms:</strong> {String(p.terms ?? "")}</p>;
  if (d.action === "distribute_revenue") return <p className="small">Amount: {money(Number(p.amount_minor ?? 0), String(p.currency ?? ""))}. This writes a statement only; Agora moves no money.</p>;
  if (d.action === "release_model") return <p className="small">Fixes the owners’ shares and the licence of this version for good.</p>;
  if (d.action === "dissolve") return <p className="small">No more data, rounds or votes after this. Released models keep their owners.</p>;
  if (d.action === "change_rulebook") {
    const next = p.rulebook as Rulebook | undefined;
    if (!next) return null;
    const now = ruleLines(coop.rulebook);
    const diff = d.status === "open" ? ruleLines(next).filter((l) => now.find((x) => x.q === l.q)?.a !== l.a) : [];
    return (
      <>
        {diff.length > 0 && <ul className="small">{diff.map((l) => <li key={l.q} style={{ overflowWrap: "anywhere" }}><strong>{l.q}:</strong> {l.a} <span className="muted">(now: {now.find((x) => x.q === l.q)?.a ?? "nothing"})</span></li>)}</ul>}
        <details><summary className="small">All rules as proposed</summary><RulesView rules={next} /></details>
      </>
    );
  }
  return null;
}
