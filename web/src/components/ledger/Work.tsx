"use client";
import { useState, type FormEvent } from "react";
import { AskButton, ConfirmButton } from "@/components/Confirm";
import { Glyph } from "@/components/Glyph";
import { BottomSheet } from "@/components/kit/BottomSheet";
import { Select } from "@/components/kit/Select";
import { Async, EmptyState } from "@/components/ui";
import { ErrorLine, Field, FilePick, State, useAct, type HashedFile } from "@/components/evidence/parts";
import s from "@/components/evidence/evidence.module.css";
import { CONTRIBUTION_KINDS, KIND_LABEL, ledger, type Contribution, type ContributionKind, type Subject } from "@/lib/api/ledger";
import { formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { RoleChecks } from "./RoleChecks";
import { ReportContent } from "@/components/ReportContent";

const NEW = "\u0000new";

/** Log work, or correct an earlier entry (`fixes`). */
export function WorkForm({ groupId, subjects, fixes, onDone }: { groupId: string; subjects: Subject[]; fixes?: Contribution; onDone: () => void }) {
  const [subject, setSubject] = useState(fixes?.subject_id ?? subjects[0]?.subject_id ?? NEW);
  const [name, setName] = useState("");
  const [kind, setKind] = useState<ContributionKind>(fixes?.kind ?? "code");
  const [text, setText] = useState(fixes?.description ?? "");
  const [date, setDate] = useState(fixes?.date ?? "");
  const [links, setLinks] = useState((fixes?.links ?? []).join("\n"));
  const [file, setFile] = useState<HashedFile | null>(null);
  const [roles, setRoles] = useState<string[]>(fixes?.credit_roles ?? []);
  const mapping = useApi(() => ledger.mapping(groupId), [groupId]);
  const { busy, error, setError, run } = useAct();
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const subject_id = (subject === NEW ? name : subject).trim();
    if (!subject_id) return setError("Name the project or paper.");
    if (!text.trim()) return setError("Say in a sentence what was done.");
    const ok = await run(() => ledger.log({ group_id: groupId, subject_id, kind, description: text.trim(), links: links.split(/\s+/).filter(Boolean), hashes: file ? [file.sha256] : fixes?.hashes ?? [],
      date: date || undefined, corrects_id: fixes?.id, credit_roles: roles }), fixes ? "Corrected" : "Added to the ledger");
    if (ok) onDone();
  };
  return (
    <form className="stack" onSubmit={submit} aria-label={fixes ? "Correct an entry" : "Add work"} noValidate>
      {!fixes && <Field id="lw-subject" label="Project or paper">
        <Select id="lw-subject" value={subject} onChange={setSubject} options={[...subjects.map((x) => ({ value: x.subject_id, label: x.label })), { value: NEW, label: "Something new…" }]} /></Field>}
      {!fixes && subject === NEW && <Field id="lw-name" label="Its name"><input id="lw-name" type="text" maxLength={120} value={name} onChange={(e) => setName(e.target.value)} /></Field>}
      <Field id="lw-kind" label="Kind of work"><Select id="lw-kind" value={kind} onChange={(v) => setKind(v as ContributionKind)} options={CONTRIBUTION_KINDS.map((k) => ({ value: k, label: KIND_LABEL[k] }))} /></Field>
      <Field id="lw-text" label="What did you do?"><textarea id="lw-text" rows={3} maxLength={4000} value={text} onChange={(e) => setText(e.target.value)} /></Field>
      <Field id="lw-date" label="When (optional)" hint="Today if you leave it empty."><input id="lw-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} aria-describedby="lw-date-hint" /></Field>
      <Field id="lw-links" label="Links (optional)" hint="One per line: a commit, a document, a dataset."><textarea id="lw-links" rows={2} value={links} onChange={(e) => setLinks(e.target.value)} aria-describedby="lw-links-hint" /></Field>
      <FilePick label="File (optional)" value={file} onChange={setFile} />
      {mapping.data && <details className={s.tech}><summary>Credit roles</summary>
        <p className="small muted">Leave all empty to use the usual roles for this kind of work: {(mapping.data.mapping[kind] ?? []).join(", ") || "none"}.</p>
        <RoleChecks legend="Roles for this entry" roles={mapping.data.roles} value={roles} onChange={setRoles} /></details>}
      <ErrorLine text={error} />
      <div><button className="btn btn-primary" disabled={busy}>{busy ? "Saving…" : fixes ? "Save correction" : "Add to the ledger"}</button></div>
      <p className="small muted flush">{fixes ? "The old entry stays visible as replaced. Confirmations start again." : "Everyone in the group sees it. The others can confirm it or object."}</p>
    </form>
  );
}

function EntryState({ x }: { x: Contribution }) {
  if (x.retracted) return <State tone="quiet" k="withdraw">Taken back</State>;
  if (x.status === "superseded") return <State tone="quiet" k="edition">Replaced by a correction</State>;
  if (x.status === "disputed") return <State tone="bad" k="dispute">Someone objects</State>;
  if (x.status === "confirmed") return <State tone="ok" k="done">Confirmed by {x.reviews.filter((r) => r.verdict === "confirm").map((r) => r.name).join(", ")}</State>;
  return <State tone="quiet" k="wait">Nobody has confirmed it yet</State>;
}

function Entry({ x, onChange, onFix }: { x: Contribution; onChange: () => void; onFix: () => void }) {
  const { busy, error, run } = useAct();
  const live = !x.retracted && x.status !== "superseded";
  const act = (fn: () => Promise<unknown>, done: string) => run(fn, done).then((ok) => { if (ok) onChange(); });
  return (
    <li className={`card ${s.item}`}>
      <Glyph k="ledger" size="lg" />
      <div className={s.body}>
        <h2 className={s.title}>{x.description || KIND_LABEL[x.kind]}</h2>
        <p className={s.meta}>{x.mine ? "You" : x.name} · {KIND_LABEL[x.kind]} · {x.subject_id} · {formatDay(x.date)}{x.logged_at && x.logged_at.slice(0, 10) !== x.date ? `, logged ${formatDay(x.logged_at)}` : ""}{x.hashes.length ? " · file recorded" : ""}</p>
        {x.links.length > 0 && <p className={s.meta}>{x.links.map((l) => <a key={l} href={l} target="_blank" rel="noreferrer nofollow ugc" style={{ marginRight: 12 }}>{l.replace(/^https?:\/\//, "")}</a>)}</p>}
        <EntryState x={x} />
        {x.status === "disputed" && x.reviews.filter((r) => r.verdict === "dispute").map((r) => <p key={r.user_id} className="small flush"><strong>{r.name}:</strong> {r.note || "No reason given."}</p>)}
        {x.status === "disputed" && live && <p className="small muted flush">{x.mine ? "Correct the entry, or talk with them. It does not count for credit until this is settled." : "It does not count for credit until this is settled."}</p>}
        <ErrorLine text={error} />
        <div><ReportContent surface="ledger:contribution" id={x.id} what="this entry" mine={x.mine} /></div>
        {live && (
          <div className={s.actions}>
            {!x.mine && x.my_verdict !== "confirm" && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void act(() => ledger.review(x.id, "confirm"), "Confirmed")}>Confirm</button>}
            {!x.mine && x.my_verdict !== "dispute" && <AskButton label="Object" prompt="What is not right?" submitLabel="Object" required onSubmit={(t) => act(() => ledger.review(x.id, "dispute", t), "Objection saved")} />}
            {x.mine && <button type="button" className="btn btn-sm" onClick={onFix}>Correct</button>}
            {x.mine && <ConfirmButton label="Take back" question="Take it back? It stays visible as taken back." yesLabel="Take back" onConfirm={() => act(() => ledger.retract(x.id), "Taken back")} />}
          </div>
        )}
      </div>
    </li>
  );
}

export function Work({ groupId }: { groupId: string }) {
  const [subject, setSubject] = useState("");
  const [form, setForm] = useState<{ fixes?: Contribution } | null>(null);
  const subjects = useApi(() => ledger.subjects(groupId), [groupId]);
  const list = useApi(() => ledger.contributions(groupId, subject || undefined), [groupId, subject]);
  const refresh = () => { list.reload(); subjects.reload(); };
  return (
    <div className="stack">
      <div className="spread">
        {(subjects.data?.length ?? 0) > 1 ? <div style={{ minWidth: 200, flex: "0 1 320px" }}><Select aria-label="Project or paper" value={subject} onChange={setSubject}
          options={[{ value: "", label: "All projects" }, ...(subjects.data ?? []).map((x) => ({ value: x.subject_id, label: x.label }))]} /></div> : <span />}
        <button type="button" className="btn btn-primary" onClick={() => setForm({})}>Add work</button>
      </div>
      <Async state={list} empty={(d) => !d.length} emptyState={<EmptyState k="ledger" title="Nothing logged yet" text="Write down who did what while you still remember. It makes author lists much easier later." actions={[{ label: "Add work", onClick: () => setForm({}) }]} />}>
        {(d) => <ul className={s.list}>{d.map((x) => <Entry key={x.id} x={x} onChange={refresh} onFix={() => setForm({ fixes: x })} />)}</ul>}
      </Async>
      <BottomSheet open={form !== null} onClose={() => setForm(null)} title={form?.fixes ? "Correct your entry" : "Add work"} width={560}>
        {form && <WorkForm groupId={groupId} subjects={subjects.data ?? []} fixes={form.fixes} onDone={() => { setForm(null); refresh(); }} />}
      </BottomSheet>
    </div>
  );
}
