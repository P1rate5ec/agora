"use client";
import Link from "next/link";
import { useState } from "react";
import { blindValidation, type PublicStudy, type Study } from "@/lib/api/blindvalidation";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState } from "@/components/ui";
import { ErrorLine, messageOf, day } from "@/components/trust/parts";
import css from "@/components/trust/trust.module.css";
import { deadlineLine, isOver, myTurn, nowTitle, READING } from "./words";

const href = (id: string) => `/blind-validation/${encodeURIComponent(id)}`;

function StudyItem({ s }: { s: Study }) {
  const other = s.your_role === "team" ? (s.lab_name ? `Lab: ${s.lab_name}` : "No lab yet") : `For ${s.team_name ?? "a team"}`;
  return (
    <li className={css.item}>
      <Link href={href(s.id)} className={css.link}>
        <span className={css.title}>{s.title}</span>
        <span className={css.sub}>{[s.your_role === "team" ? "Your study" : "You are the lab", other, s.field].filter(Boolean).join(" · ")}</span>
        <span className={`${css.turn} ${myTurn(s) ? css.mine : ""}`}>{nowTitle(s)}</span>
        {deadlineLine(s) && <span className={css.sub}>{deadlineLine(s)}</span>}
      </Link>
    </li>
  );
}

function Group({ title, items }: { title: string; items: Study[] }) {
  if (!items.length) return null;
  return <section><h2>{title}</h2><ul className={css.list} aria-label={title}>{items.map((s) => <StudyItem key={s.id} s={s} />)}</ul></section>;
}

export function MyStudies({ onNew }: { onNew: () => void }) {
  const state = useApi(() => blindValidation.mine(), []);
  return (
    <Async state={state} skeleton="row" skeletonCount={3} empty={(d) => d.length === 0} emptyState={
      <EmptyState k="cover" title="No studies yet" text="Write down what you expect, seal it, and let an independent lab measure it without knowing. Invitations to run somebody else's study show up here too."
        actions={[{ label: "New study", onClick: onNew }]} />}>
      {(all) => (
        <div className={css.sections}>
          <Group title="Your turn" items={all.filter(myTurn)} />
          <Group title="Waiting for the other side" items={all.filter((s) => !isOver(s) && !myTurn(s))} />
          <Group title="Finished" items={all.filter(isOver)} />
        </div>)}
    </Async>
  );
}

const verdict = (s: PublicStudy) => {
  const { team, lab } = s.readings;
  if (team && lab) return team.reading === lab.reading ? `Both sides: ${READING[team.reading].toLowerCase()}` : "The two sides read it differently";
  const one = team ?? lab;
  return one ? `${team ? "Team" : "Lab"}: ${READING[one.reading].toLowerCase()}` : "No reading yet";
};

export function PublishedStudies() {
  const state = useApi(() => blindValidation.published(), []);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function more(before: string) {
    setBusy(true); setErr(null);
    try {
      const next = await blindValidation.published(before);
      state.setData((cur) => ({ items: [...(cur?.items ?? []), ...next.items], next_before: next.next_before }));
    } catch (e) { setErr(messageOf(e)); } finally { setBusy(false); }
  }
  return (
    <Async state={state} skeleton="row" skeletonCount={3} empty={(d) => d.items.length === 0}
      emptyState={<EmptyState k="cover" title="Nothing published yet" text="Every finished study appears here, whether the prediction held or not." />}>
      {(d) => (
        <>
          <ul className={css.list} aria-label="Published studies">
            {d.items.map((s) => (
              <li key={s.id} className={css.item}>
                <Link href={`${href(s.id)}?view=published`} className={css.link}>
                  <span className={css.title}>{s.title}</span>
                  <span className={css.sub}>{[s.field, `${s.team_name ?? "A member"} with ${s.lab_name ?? "a lab"}`, day(s.published_at)].filter(Boolean).join(" · ")}</span>
                  <span className={css.turn}>{verdict(s)}</span>
                </Link>
              </li>))}
          </ul>
          <ErrorLine error={err} />
          {d.next_before && <p style={{ marginTop: 16 }}><button type="button" className="btn" disabled={busy} onClick={() => void more(d.next_before!)}>{busy ? "Loading…" : "Show more"}</button></p>}
        </>)}
    </Async>
  );
}
