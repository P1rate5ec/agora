"use client";
import { useState } from "react";
import Link from "next/link";
import { signedSkills, type Install, type SkillSummary } from "@/lib/api/signedskills";
import { useApi } from "@/lib/useApi";
import { ConfirmButton } from "@/components/Confirm";
import { Async, EmptyState, StatusTag } from "@/components/ui";
import { toast } from "@/components/kit";
import { Problem, SkillFacts, SkillStatus, skillHref, useAction, useSettled } from "./shared";

const PAGE = 50;

function SkillCard({ s }: { s: SkillSummary }) {
  return (
    <li className="card stack">
      <div className="spread">
        <h2 style={{ margin: 0 }}><Link href={skillHref(s.version_id)}>{s.name}</Link></h2>
        <SkillStatus s={s} />
      </div>
      {s.description && <p style={{ margin: 0, overflowWrap: "anywhere" }}>{s.description}</p>}
      <SkillFacts s={s} />
    </li>
  );
}
const List = ({ rows, label }: { rows: SkillSummary[]; label: string }) => (
  <ul className="stack" aria-label={label} style={{ listStyle: "none", padding: 0, margin: 0 }}>{rows.map((s) => <SkillCard key={s.version_id} s={s} />)}</ul>
);

export function BrowseSkills() {
  const [q, setQ] = useState("");
  const words = useSettled(q.trim());
  const state = useApi(() => signedSkills.browse(words), [words]);
  const [more, setMore] = useState<{ words: string; rows: SkillSummary[]; end: boolean } | null>(null);
  const act = useAction();
  const extra = more?.words === words ? more : null;
  return (
    <div className="stack">
      <p className="notice" role="note">
        A skill is a set of instructions for an AI assistant. Each one here is signed by its author and passed its tests.
        That shows who stands behind the text. It does not promise that the text is right for you: read it before you install it.
      </p>
      <div className="field">
        <label htmlFor="sk-q">Search skills</label>
        <input id="sk-q" type="search" value={q} maxLength={200} placeholder="Citations, figures, statistics…" onChange={(e) => setQ(e.target.value)} />
      </div>
      <Async state={state} empty={(d) => d.length === 0} emptyState={words
        ? <EmptyState k="skill" title="No match" text="No published skill has all of these words." actions={[{ label: "Clear the search", onClick: () => setQ("") }]} />
        : <EmptyState k="skill" title="No skills yet" text="Verified experts can write the first one." actions={[{ label: "Write a skill", href: "/signed-skills/new" }]} />}>
        {(d) => {
          const rows = [...d, ...(extra?.rows ?? [])];
          return (
            <>
              <List rows={rows} label="Skills" />
              <Problem err={act.err} />
              {d.length === PAGE && !extra?.end && (
                <div><button type="button" className="btn" disabled={act.busy} onClick={() => void act.run(async () => {
                  const next = await signedSkills.browse(words, rows.length);
                  const have = new Set(rows.map((r) => r.version_id));
                  setMore({ words, rows: [...(extra?.rows ?? []), ...next.filter((r) => !have.has(r.version_id))], end: next.length < PAGE });
                })}>{act.busy ? "Loading…" : "Show more"}</button></div>
              )}
            </>
          );
        }}
      </Async>
    </div>
  );
}

export function MySkills() {
  const state = useApi(() => signedSkills.mine(), []);
  return (
    <Async state={state} empty={(d) => d.length === 0} emptyState={
      <EmptyState k="skill" title="You have not written a skill" text="Write down how you do something well, add a few tests, and sign it." actions={[{ label: "Write a skill", href: "/signed-skills/new" }]} />}>
      {(d) => <List rows={d} label="My skills" />}
    </Async>
  );
}

const STATE: Record<Install["status"], { status: string; label: string }> = {
  ok: { status: "active", label: "In use" }, withdrawn: { status: "revoked", label: "Withdrawn" },
  paused: { status: "paused", label: "Paused" }, broken: { status: "failed", label: "Not in use" },
};

function InstallRow({ i, onChange }: { i: Install; onChange: () => void }) {
  const { busy, err, run } = useAction();
  const t = STATE[i.status];
  return (
    <li className="card stack">
      <div className="spread">
        <h3 style={{ margin: 0 }}><Link href={skillHref(i.version_id)}>{i.name}</Link> <span className="small muted">version {i.version}</span></h3>
        <StatusTag status={t.status} label={t.label} />
      </div>
      {i.why && <p style={{ margin: 0 }}>{i.why} {i.status !== "ok" && "The assistant does not use it."}</p>}
      {i.update && (
        <p style={{ margin: 0 }}>
          <Link href={skillHref(i.update.version_id)}>Version {i.update.version}</Link> is out.{i.update.changes && ` What changed: ${i.update.changes}`}
        </p>
      )}
      <Problem err={err} />
      {i.can_manage ? (
        <div className="row">
          {i.update && <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={() => void run(async () => {
            await signedSkills.update(i.install_id); toast(`${i.name} updated`); onChange();
          })}>{busy ? "Updating…" : `Update to version ${i.update.version}`}</button>}
          <ConfirmButton label="Remove" yesLabel="Remove" question={`Remove ${i.name} from ${i.target.name}?`} onConfirm={() => run(async () => {
            await signedSkills.uninstall(i.install_id); toast(`${i.name} removed`); onChange();
          })} />
        </div>
      ) : <p className="small muted" style={{ margin: 0 }}>A group admin can change this.</p>}
    </li>
  );
}

export function InstalledSkills() {
  const state = useApi(() => signedSkills.installs(), []);
  return (
    <Async state={state} empty={(d) => d.length === 0} emptyState={
      <EmptyState k="skill" title="Nothing installed" text="Skills you add to your groups or your own assistant show up here." actions={[{ label: "Browse skills", href: "/signed-skills" }]} />}>
      {(d) => {
        const places = [...new Map(d.map((i) => [`${i.target.kind}:${i.target.id}`, i.target])).values()];
        return (
          <div className="stack" style={{ gap: 24 }}>
            {places.map((p) => (
              <section key={p.id} aria-label={p.name} className="stack">
                <h2 style={{ margin: 0 }}>{p.name[0]?.toUpperCase()}{p.name.slice(1)}</h2>
                <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }}>
                  {d.filter((i) => i.target.id === p.id && i.target.kind === p.kind).map((i) => <InstallRow key={i.install_id} i={i} onChange={state.reload} />)}
                </ul>
              </section>
            ))}
            <p className="small muted">A skill never gives an assistant new permissions. In a group it is used only while the group&apos;s assistant is on.</p>
          </div>
        );
      }}
    </Async>
  );
}
