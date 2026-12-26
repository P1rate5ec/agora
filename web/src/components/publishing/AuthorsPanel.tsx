"use client";
import { useState } from "react";
import { groups } from "@/lib/api";
import { CREDIT_ROLES, publishing, type AuthorRow } from "@/lib/api/publishing";
import { useFeatures } from "@/lib/useFeatures";
import { useApi } from "@/lib/useApi";
import { EmptyState, StatusTag } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { WhenEnabled } from "@/components/WhenEnabled";
import { SectionHeading, Select } from "@/components/kit";
import type { PanelProps } from "./Workspace";
import { Problem, useAct } from "./parts";

type Row = Pick<AuthorRow, "user_id" | "name" | "roles">;

function Edit({ m, onChange, done }: PanelProps & { done: () => void }) {
  const { busy, error, run } = useAct();
  const people = useApi(() => groups.members(m.group_id), [m.group_id]);
  const [rows, setRows] = useState<Row[]>(m.authors);
  const [said, setSaid] = useState("");
  const free = (people.data ?? []).filter((p) => !(p as { is_agent?: boolean }).is_agent && !rows.some((r) => r.user_id === p.user_id));
  const move = (i: number, by: number) => {
    const next = [...rows];
    const [r] = next.splice(i, 1);
    next.splice(i + by, 0, r!);
    setRows(next);
    setSaid(`${r!.name} is now number ${i + by + 1}`);
  };
  const toggle = (i: number, role: string) => setRows(rows.map((r, k) => (k !== i ? r : { ...r, roles: r.roles.includes(role) ? r.roles.filter((x) => x !== role) : [...r.roles, role] })));
  const save = () => run(async () => {
    await publishing.setAuthors(m.id, rows.map((r) => ({ user_id: r.user_id, roles: r.roles.filter((x) => (CREDIT_ROLES as readonly string[]).includes(x)) })));
    onChange();
    done();
  }, "Author list saved");
  return (
    <section className="card stack" aria-label="Edit the author list">
      <SectionHeading>Edit the author list</SectionHeading>
      <p className="muted">In the order they are printed. Saving asks every author to confirm again.</p>
      <p className="sr-only" role="status">{said}</p>
      <ol className="pub-rows">
        {rows.map((r, i) => (
          <li key={r.user_id}>
            <div className="pub-row-main"><strong>{i + 1}. {r.name}</strong>
              <details><summary className="small">What they did{r.roles.length ? `: ${r.roles.join(", ")}` : " (nothing chosen yet)"}</summary>
                <fieldset className="pub-roles"><legend className="sr-only">What {r.name} did</legend>
                  {CREDIT_ROLES.map((role) => <label key={role} className="check"><input type="checkbox" checked={r.roles.includes(role)} onChange={() => toggle(i, role)} /> {role}</label>)}
                </fieldset></details></div>
            <div className="row">
              <button type="button" className="btn btn-sm btn-ghost" disabled={i === 0} onClick={() => move(i, -1)}>Up<span className="sr-only">: {r.name}</span></button>
              <button type="button" className="btn btn-sm btn-ghost" disabled={i === rows.length - 1} onClick={() => move(i, 1)}>Down<span className="sr-only">: {r.name}</span></button>
              <button type="button" className="btn btn-sm btn-ghost" onClick={() => { setRows(rows.filter((_, k) => k !== i)); setSaid(`${r.name} removed`); }}>Remove<span className="sr-only"> {r.name}</span></button>
            </div>
          </li>
        ))}
      </ol>
      <div className="field"><label htmlFor="pub-add-author">Add someone from the group</label>
        <Select id="pub-add-author" value="" key={rows.length} disabled={!free.length} onChange={(id) => { const p = free.find((x) => x.user_id === id); if (p) { setRows([...rows, { user_id: p.user_id, name: p.display_name, roles: [] }]); setSaid(`${p.display_name} added`); } }}
          options={[{ value: "", label: people.loading ? "Loading…" : free.length ? "Choose a member" : "Everyone in the group is listed", disabled: true }, ...free.map((p) => ({ value: p.user_id, label: p.display_name }))]} />
        <p className="hint">Authors have to be members of the group.</p></div>
      <Problem text={error ?? people.error} />
      <div className="row"><button type="button" className="btn btn-primary" disabled={busy || !rows.length} onClick={save}>{busy ? "Saving…" : "Save the list"}</button>
        <button type="button" className="btn btn-ghost" onClick={done}>Cancel</button></div>
    </section>
  );
}

/** Author list and roles from what the group logged in its contribution ledger. */
function FromLedger({ m, onChange }: PanelProps) {
  const { busy, error, run } = useAct();
  const projects = useApi(() => publishing.ledgerProjects(m.group_id), [m.group_id]);
  const [subject, setSubject] = useState("");
  if (!projects.data?.length) return null;
  return (
    <section className="card stack" aria-label="Fill in from the contribution ledger">
      <SectionHeading glyph="ledger">From the contribution ledger</SectionHeading>
      <p className="muted">Your group logged who did what. Use it to fill in the authors and their roles; you can change the list afterwards.</p>
      <div className="field"><label htmlFor="pub-ledger">Project</label>
        <Select id="pub-ledger" value={subject} onChange={setSubject} options={[{ value: "", label: "Choose a project", disabled: true }, ...projects.data.map((s) => ({ value: s, label: s }))]} /></div>
      <Problem text={error} />
      <div><button type="button" className="btn btn-sm" disabled={busy || !subject} onClick={() => run(async () => { await publishing.authorsFromLedger(m.id, subject); onChange(); }, "Author list filled in")}>Use this project</button></div>
    </section>
  );
}

export function AuthorsPanel(p: PanelProps) {
  const { m, onChange } = p;
  const { error, run } = useAct();
  const [editing, setEditing] = useState(false);
  const features = useFeatures();
  const can = m.can.includes("set_authors");
  if (editing && can) return <Edit {...p} done={() => setEditing(false)} />;
  return (
    <div className="stack">
      <section className="card stack" aria-label="Authors">
        <SectionHeading glyph="multitude" action={can ? <button type="button" className="btn btn-sm" onClick={() => setEditing(true)}>{m.authors.length ? "Edit" : "Add authors"}</button> : undefined}>Authors</SectionHeading>
        {!m.authors.length ? <EmptyState compact k="multitude" title="Nobody is listed yet" text="List everyone who did a real part of the work, in the order you want them printed." /> : (
          <ol className="pub-rows">
            {m.authors.map((a, i) => (
              <li key={a.user_id || i}><div className="pub-row-main"><strong>{i + 1}. {a.name}</strong><p className="small muted">{a.roles.length ? a.roles.join(", ") : "No role given"}</p></div>
                {m.status !== "draft" && <StatusTag status={a.confirmed ? "confirmed" : "pending"} label={a.confirmed ? "Confirmed" : a.gone ? "Account deleted" : "Not confirmed yet"} />}</li>
            ))}
          </ol>
        )}
        {m.authors.some((a) => a.gone && !a.confirmed) && <p className="small muted">Somebody who deleted their account cannot approve new text. Their name stays on the versions they approved and is left out of later ones.</p>}
        <p className="small muted">{can ? "Each author has to confirm the final text before it can be posted." : "The list is fixed now that the paper is public."}</p>
        <Problem text={error} />
        {m.can.includes("step_down") && <div><ConfirmButton label="Take my name off" question="Take yourself off the author list? The others have to confirm again." yesLabel="Take me off" onConfirm={async () => { await run(async () => { await publishing.stepDown(m.id); onChange(); }, "You are no longer listed"); }} /></div>}
      </section>
      {can && features.data && <WhenEnabled module="ledger"><FromLedger {...p} /></WhenEnabled>}
    </div>
  );
}
