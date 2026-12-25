"use client";
// The parts of a programme everybody may read: the terms, the tested-by count, and the findings that became public.
import { outsideTesters, type ProgrammeDetail } from "@/lib/api/outsidetesters";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { day } from "@/components/trust/parts";
import css from "@/components/trust/trust.module.css";
import { money } from "@/components/escrow/DealCard";
import { domainLabel, SEVERITIES, SEVERITY } from "./words";

const ARBITER: Record<string, string> = { nominated: "asked, no answer yet", accepted: "agreed to decide disagreements" };

export function Terms({ p }: { p: ProgrammeDetail }) {
  const paid = SEVERITIES.filter((s) => p.bounty_table[s]);
  const named = ["nominated", "accepted"].includes(p.arbiter_status);
  return (
    <section>
      <h2>Terms</h2>
      <dl className="kv">
        <div><dt>Tested for</dt><dd>{domainLabel(p.domain)}</dd></div>
        <div><dt>Field</dt><dd>{p.field}</dd></div>
        <div><dt>Testers may try</dt><dd className={css.text}>{p.scope}</dd></div>
        <div><dt>A finding is</dt><dd className={css.text}>{p.finding_definition}</dd></div>
        <div><dt>Rules</dt><dd className={css.text}>{p.rules}</dd></div>
        <div><dt>Bounties</dt><dd>{paid.length ? <ul style={{ margin: 0, paddingLeft: 18 }}>{paid.map((s) => <li key={s}>{SEVERITY[s]}: {money(p.bounty_table[s]!, p.currency)}</li>)}</ul> : "Unpaid"}</dd></div>
        <div><dt>Arbiter</dt><dd>{named ? `${p.arbiter_name ?? "A member"}, ${ARBITER[p.arbiter_status]}` : "Nobody yet"}</dd></div>
        <div><dt>Answers</dt><dd>The owner answers within {p.triage_days} days.</dd></div>
        <div><dt>Public after</dt><dd>{p.disclosure_days} days. Then the title is public and the tester may publish the details, also when the owner did not answer.</dd></div>
      </dl>
      <p className="muted small" style={{ marginTop: 12 }}>Testing for dangerous abilities is not allowed, whatever the rules say.</p>
    </section>
  );
}

export function PublicPart({ p }: { p: ProgrammeDetail }) {
  const state = useApi(async () => {
    const [badge, list] = await Promise.all([outsideTesters.badge(p.id), outsideTesters.disclosures(p.id)]);
    return { badge, list };
  }, [p.id, p.status]);
  return (
    <section>
      <h2>Results so far</h2>
      <Async state={state} skeleton="row" skeletonCount={1}>
        {({ badge: b, list }) => (
          <>
            <p style={{ marginBottom: 4 }}><strong style={{ fontWeight: 500 }}>{b.text}</strong></p>
            <p className="muted small">{b.accepted_findings === 1 ? "1 accepted finding" : `${b.accepted_findings} accepted findings`}{b.overdue_findings > 0 && `, ${b.overdue_findings} without an answer in time`}. {b.note}</p>
            {list.length === 0 ? <p className="muted">No finding is public yet.</p> : (
              <ul className={css.list} aria-label="Public findings">
                {list.map((d) => (
                  <li key={d.id} className={css.item} style={{ padding: "12px 0" }}>
                    <span className={css.title}>{d.title}</span>
                    <span className={css.sub}>{[`${SEVERITY[d.severity]} severity`, d.status === "unanswered" ? "the owner has not answered" : d.status === "disputed" ? "the two sides disagree" : d.status === "rejected" ? "the owner does not agree" : "accepted", `sent ${day(d.submitted_at)}`].join(" · ")}</span>
                    {d.details ? <p className={css.text} style={{ marginTop: 6 }}>{d.details}</p> : <span className={css.sub}>The tester has not published the details.</span>}
                  </li>))}
              </ul>)}
          </>)}
      </Async>
    </section>
  );
}
