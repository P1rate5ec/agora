"use client";
import { useId, useState, type FormEvent } from "react";
import type { SkillContent, SkillDraft, SkillTest, SkillTool } from "@/lib/api/signedskills";
import { Problem, useAction } from "./shared";

interface TestRow { key: number; name: string; input: string; contains: string; not: string; max: string; regex: string }
interface ToolRow { key: number; name: string; description: string; rest: SkillTool }
let nextKey = 1;
const lines = (s: string) => s.split("\n").map((x) => x.trim()).filter(Boolean);
const emptyTest = (): TestRow => ({ key: nextKey++, name: "", input: "", contains: "", not: "", max: "", regex: "" });
const toRow = (t: SkillTest): TestRow => ({ key: nextKey++, name: t.name, input: t.input, contains: (t.expect.contains ?? []).join("\n"), not: (t.expect.not_contains ?? []).join("\n"), max: t.expect.max_chars ? String(t.expect.max_chars) : "", regex: t.expect.regex ?? "" });

function toTest(r: TestRow): SkillTest {
  const expect: SkillTest["expect"] = {};
  if (lines(r.contains).length) expect.contains = lines(r.contains);
  if (lines(r.not).length) expect.not_contains = lines(r.not);
  if (r.max.trim()) expect.max_chars = Number(r.max);
  if (r.regex.trim()) expect.regex = r.regex.trim();
  return { name: r.name.trim(), input: r.input.trim(), expect };
}

/** What is missing before saving, in the words of the form. The server checks everything again. */
export function missing(d: SkillDraft): string | null {
  if (!d.name) return "Give the skill a name.";
  if (!d.instructions) return "Write the instructions.";
  if (!d.tests.length) return "Add at least one test.";
  for (const [i, t] of d.tests.entries()) {
    if (!t.input) return `Test ${i + 1}: write the question to ask.`;
    if (!Object.keys(t.expect).length) return `Test ${i + 1}: say what a good answer contains or must not contain.`;
    if (t.expect.max_chars !== undefined && !(Number.isInteger(t.expect.max_chars) && t.expect.max_chars >= 1 && t.expect.max_chars <= 20000)) return `Test ${i + 1}: the longest answer must be a whole number up to 20000.`;
  }
  if (!d.tests.some((t) => t.expect.contains || t.expect.regex)) return "At least one test must say what a good answer contains. Otherwise an empty answer would pass.";
  return null;
}

function TestCard({ t, n, onChange, onRemove }: { t: TestRow; n: number; onChange: (t: TestRow) => void; onRemove?: () => void }) {
  const id = useId();
  const set = (k: keyof TestRow) => (e: { target: { value: string } }) => onChange({ ...t, [k]: e.target.value });
  return (
    <fieldset className="card stack" aria-label={`Test ${n}`}>
      <div className="spread"><h3 style={{ margin: 0 }}>Test {n}</h3>{onRemove && <button type="button" className="btn btn-sm btn-ghost" onClick={onRemove} aria-label={`Remove test ${n}`}>Remove</button>}</div>
      <div className="field"><label htmlFor={`${id}-i`}>Question to ask</label><textarea id={`${id}-i`} rows={3} maxLength={4000} value={t.input} onChange={set("input")} /></div>
      <div className="field"><label htmlFor={`${id}-c`}>The answer must contain</label>
        <textarea id={`${id}-c`} rows={2} value={t.contains} onChange={set("contains")} /><span className="hint">One word or phrase per line. Capital letters do not matter.</span></div>
      <div className="field"><label htmlFor={`${id}-n`}>The answer must not contain</label>
        <textarea id={`${id}-n`} rows={2} value={t.not} onChange={set("not")} /><span className="hint">One word or phrase per line. Optional.</span></div>
      <details open={!!(t.name || t.max || t.regex) || undefined}><summary>More for this test</summary>
        <div className="stack" style={{ marginTop: 12 }}>
          <div className="field"><label htmlFor={`${id}-t`}>Short name</label><input id={`${id}-t`} maxLength={120} value={t.name} onChange={set("name")} placeholder={`Test ${n}`} /></div>
          <div className="field"><label htmlFor={`${id}-m`}>Longest answer, in characters</label><input id={`${id}-m`} type="number" min={1} max={20000} step={1} value={t.max} onChange={set("max")} /></div>
          <div className="field"><label htmlFor={`${id}-r`}>Pattern the answer must match</label><input id={`${id}-r`} maxLength={200} value={t.regex} onChange={set("regex")} spellCheck={false} autoCapitalize="off" /><span className="hint">For experts: a regular expression, such as \d{"{4}"} for a year.</span></div>
        </div>
      </details>
    </fieldset>
  );
}

/** Write or change a skill. `version` above 1 also asks what changed. */
export function SkillForm({ start, version, submitLabel, onSubmit, onCancel }: {
  start?: SkillContent | SkillDraft | null; version: number; submitLabel: string; onSubmit: (d: SkillDraft) => Promise<void>; onCancel: () => void;
}) {
  const id = useId();
  const [name, setName] = useState(start?.name ?? "");
  const [description, setDescription] = useState(start?.description ?? "");
  const [changes, setChanges] = useState(start && "version" in start && start.version === version ? start.changes ?? "" : "");
  const [instructions, setInstructions] = useState(start?.instructions ?? "");
  const [tests, setTests] = useState<TestRow[]>(() => (start?.tests.length ? start.tests.map(toRow) : [emptyTest()]));
  const [tools, setTools] = useState<ToolRow[]>(() => (start?.tools ?? []).map((t) => ({ key: nextKey++, name: String(t.name ?? ""), description: String(t.description ?? ""), rest: t })));
  const { busy, err, run, setErr } = useAction();
  function submit(e: FormEvent) {
    e.preventDefault();
    const d: SkillDraft = {
      name: name.trim(), description: description.trim(), changes: changes.trim(), instructions: instructions.trim(), tests: tests.map(toTest),
      tools: tools.filter((t) => t.name.trim()).map((t) => ({ ...t.rest, name: t.name.trim(), description: t.description.trim() })),
    };
    const m = missing(d);
    if (m) { setErr(m); return; }
    void run(() => onSubmit(d));
  }
  return (
    <form className="stack" onSubmit={submit} aria-label="Skill" noValidate>
      <section className="card stack" aria-labelledby={`${id}-a`}>
        <h2 id={`${id}-a`}>The skill</h2>
        <div className="field"><label htmlFor={`${id}-name`}>Name</label><input id={`${id}-name`} maxLength={120} value={name} onChange={(e) => setName(e.target.value)} required /></div>
        <div className="field"><label htmlFor={`${id}-d`}>What it is for</label><textarea id={`${id}-d`} rows={2} maxLength={2000} value={description} onChange={(e) => setDescription(e.target.value)} /><span className="hint">One or two sentences. Members see this in the list.</span></div>
        <div className="field"><label htmlFor={`${id}-ins`}>Instructions for the assistant</label>
          <textarea id={`${id}-ins`} rows={10} maxLength={20000} value={instructions} onChange={(e) => setInstructions(e.target.value)} required />
          <span className="hint">Write it as you would tell a new colleague. Once published, every member can read it, so leave out unpublished results.</span></div>
        {version > 1 && <div className="field"><label htmlFor={`${id}-ch`}>What changed</label><input id={`${id}-ch`} maxLength={1000} value={changes} onChange={(e) => setChanges(e.target.value)} /><span className="hint">People who use an earlier version see this.</span></div>}
      </section>
      <section className="stack" aria-labelledby={`${id}-t`} style={{ marginTop: 16 }}>
        <h2 id={`${id}-t`} style={{ margin: 0 }}>Tests</h2>
        <p className="muted" style={{ margin: 0 }}>The assistant gets your instructions and each question. All tests must pass before the skill can be published.</p>
        {tests.map((t, i) => <TestCard key={t.key} t={t} n={i + 1} onChange={(n) => setTests(tests.map((x) => (x.key === t.key ? n : x)))} onRemove={tests.length > 1 ? () => setTests(tests.filter((x) => x.key !== t.key)) : undefined} />)}
        <div><button type="button" className="btn btn-sm" disabled={tests.length >= 20} onClick={() => setTests([...tests, emptyTest()])}>Add a test</button></div>
      </section>
      <details className="card" open={tools.length > 0 || undefined}><summary>Tools it is written for (optional)</summary>
        <div className="stack" style={{ marginTop: 12 }}>
          <p className="small muted" style={{ margin: 0 }}>Only a note for readers. A skill never gives an assistant a tool or a permission.</p>
          {tools.map((t, i) => (
            <div key={t.key} className="stack">
              <div className="field"><label htmlFor={`${id}-tn${t.key}`}>Tool {i + 1}</label><input id={`${id}-tn${t.key}`} maxLength={200} value={t.name} onChange={(e) => setTools(tools.map((x) => (x.key === t.key ? { ...x, name: e.target.value } : x)))} /></div>
              <div className="field"><label htmlFor={`${id}-td${t.key}`}>What it is used for</label><input id={`${id}-td${t.key}`} maxLength={1000} value={t.description} onChange={(e) => setTools(tools.map((x) => (x.key === t.key ? { ...x, description: e.target.value } : x)))} /></div>
              <div><button type="button" className="btn btn-sm btn-ghost" onClick={() => setTools(tools.filter((x) => x.key !== t.key))}>Remove tool {i + 1}</button></div>
            </div>
          ))}
          <div><button type="button" className="btn btn-sm" disabled={tools.length >= 20} onClick={() => setTools([...tools, { key: nextKey++, name: "", description: "", rest: {} }])}>Add a tool</button></div>
        </div>
      </details>
      <Problem err={err} />
      <div className="row"><button className="btn btn-primary" disabled={busy}>{busy ? "Saving…" : submitLabel}</button><button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button></div>
    </form>
  );
}
