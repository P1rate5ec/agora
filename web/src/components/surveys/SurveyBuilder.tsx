"use client";
import { Select } from "@/components/kit/Select";
import { useState, type FormEvent } from "react";
import { groups as groupsApi } from "@/lib/api/groups";
import {
  MAX_QUESTIONS, QUESTION_LABELS, QUESTION_TYPES, money, surveys, type OwnedSurvey, type Question, type QuestionType, type SurveyInput,
} from "@/lib/api/surveys";
import { useApi } from "@/lib/useApi";
import { Glyph } from "@/components/Glyph";

type Draft = Partial<Question> & { key: number; optionsText?: string };
const lines = (s: string) => s.split("\n").map((x) => x.trim()).filter(Boolean);
const tags = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);
let seq = 0;
const blank = (type: QuestionType = "single"): Draft => ({ key: ++seq, type, text: "", required: true, optionsText: "", min: type === "scale" ? 1 : null, max: type === "scale" ? 5 : null });

/** Question editor for one row: the inputs depend on the type the API supports (service.validate_questions). */
function QuestionRow({ q, i, onChange, onRemove }: { q: Draft; i: number; onChange: (q: Draft) => void; onRemove: () => void }) {
  const id = `q${q.key}`;
  const opts = lines(q.optionsText ?? "");
  return (
    <fieldset className="card stack" aria-label={`Question ${i + 1}`}>
      <div className="spread">
        <strong>Question {i + 1}</strong>
        <button type="button" className="btn btn-sm btn-ghost" onClick={onRemove}>Remove</button>
      </div>
      <div className="row">
        <div className="field"><label htmlFor={`${id}-type`}>Type</label>
          <Select id={`${id}-type`} value={q.type} onChange={(v) => onChange({ ...blank(v as QuestionType), key: q.key, text: q.text, optionsText: q.optionsText })} options={QUESTION_TYPES.map((t) => ({ value: String(t), label: QUESTION_LABELS[t] }))} />
        </div>
        {q.type !== "attention" && (
          <label className="check"><input type="checkbox" checked={q.required ?? true} onChange={(e) => onChange({ ...q, required: e.target.checked })} /> Required</label>
        )}
      </div>
      <div className="field"><label htmlFor={`${id}-text`}>Question text</label>
        <input id={`${id}-text`} type="text" maxLength={500} required value={q.text ?? ""} onChange={(e) => onChange({ ...q, text: e.target.value })} />
      </div>
      {(q.type === "single" || q.type === "multi" || q.type === "attention") && (
        <div className="field"><label htmlFor={`${id}-opts`}>Options (one per line, 2 to 12)</label>
          <textarea id={`${id}-opts`} rows={4} value={q.optionsText ?? ""} onChange={(e) => onChange({ ...q, optionsText: e.target.value })} />
        </div>
      )}
      {q.type === "attention" && (
        <div className="field"><label htmlFor={`${id}-exp`}>Correct answer (people who miss it are left out of results)</label>
          <Select id={`${id}-exp`} value={q.expected ?? ""} onChange={(v) => onChange({ ...q, expected: v })} required options={[{ value: "", label: "Choose…" }, ...opts.map((o) => ({ value: String(o), label: o }))]} />
        </div>
      )}
      {(q.type === "scale" || q.type === "number") && (
        <div className="row">
          <div className="field"><label htmlFor={`${id}-min`}>Lowest{q.type === "scale" ? " (0 to 10)" : " (optional)"}</label>
            <input id={`${id}-min`} type="number" min={q.type === "scale" ? 0 : undefined} max={q.type === "scale" ? 10 : undefined} value={q.min ?? ""}
              onChange={(e) => onChange({ ...q, min: e.target.value === "" ? null : Number(e.target.value) })} /></div>
          <div className="field"><label htmlFor={`${id}-max`}>Highest{q.type === "scale" ? " (0 to 10)" : " (optional)"}</label>
            <input id={`${id}-max`} type="number" min={q.type === "scale" ? 0 : undefined} max={q.type === "scale" ? 10 : undefined} value={q.max ?? ""}
              onChange={(e) => onChange({ ...q, max: e.target.value === "" ? null : Number(e.target.value) })} /></div>
          {q.type === "scale" && (
            <div className="field"><label htmlFor={`${id}-labels`}>End labels (optional, comma separated)</label>
              <input id={`${id}-labels`} type="text" placeholder="Not at all, Very" value={(q.labels ?? []).join(", ")} onChange={(e) => onChange({ ...q, labels: tags(e.target.value) })} /></div>
          )}
        </div>
      )}
    </fieldset>
  );
}

const fromSaved = (q: Question): Draft => ({ ...q, key: ++seq, optionsText: (q.options ?? []).join("\n") });

/** Create a group poll (free) or an Agora-wide survey (paid, optionally sponsored and reviewed). Saves a draft.
 * With `initial`, edits that draft instead (who answers is fixed once saved). */
export function SurveyBuilder({ onCreated, initial }: { onCreated: (s: OwnedSurvey) => void; initial?: OwnedSurvey }) {
  const pricing = useApi(() => surveys.pricing(), []);
  const myGroups = useApi(() => groupsApi.mine(), []);
  const [audience, setAudience] = useState<"group" | "agora">(initial?.audience ?? "group");
  const [sponsored, setSponsored] = useState(initial?.sponsored ?? false);
  const [approved, setApproved] = useState(initial?.ethics.approved ?? false);
  const [qs, setQs] = useState<Draft[]>(() => (initial?.questions.length ? initial.questions.map(fromSaved) : [blank()]));
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const p = pricing.data;

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    const s = (k: string) => String(fd.get(k) ?? "").trim();
    const input: SurveyInput = {
      audience, title: s("title"), description: s("description"),
      questions: qs.map(({ key: _k, optionsText, ...q }) => { void _k; return { ...q, options: lines(optionsText ?? "") }; }),
    };
    if (audience === "group") input.group_id = initial ? initial.group_id : s("group_id");
    else {
      Object.assign(input, {
        group_id: s("pay_group") || null, consent_text: s("consent_text"), raw_export: fd.get("raw_export") === "on",
        retention_days: Number(s("retention_days") || 365), min_k: Number(s("min_k") || 10),
        targeting: { fields: tags(s("fields")), topics: tags(s("topics")) },
        ethics: { board: s("board"), protocol_id: s("protocol_id"), institution: s("institution"), contact: s("contact"), approved },
        sponsored, sponsor_name: s("sponsor_name"),
      });
    }
    setBusy(true);
    setErr(null);
    try {
      onCreated(await (initial ? surveys.update(initial.id, input) : surveys.create(input)));
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Could not save the survey");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="stack" onSubmit={submit} aria-label={initial ? "Edit draft" : "New survey"}>
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      <div className="card stack">
        {initial ? <p className="small muted">{initial.audience === "group" ? "A poll in your group." : "A survey for Agora members."} To change who answers, make a new survey.</p> : (
        <div className="field"><label htmlFor="sv-aud">Who answers</label>
          <Select id="sv-aud" value={audience} onChange={(v) => setAudience(v as "group" | "agora")} options={[{ value: "group", label: "Group poll (free)" }, { value: "agora", label: <>Agora-wide ({p ? money(p.agora_survey.price_minor, p.currency) : "paid"})</> }]} />
        </div>
        )}
        {audience === "agora" && p?.paid_available === false && (
          <p className="notice" role="note">Posting across Agora is paid, and billing is not available yet. You can write and save a draft now and publish it later. Polls in your groups are free and work today.</p>
        )}
        {audience === "group" && initial ? null : audience === "group" ? (
          <div className="field"><label htmlFor="sv-group">Group</label>
            <Select id="sv-group" name="group_id" required options={(myGroups.data ?? []).map((g) => ({ value: String(g.id), label: g.name }))} />
            <span className="small muted">Members answer anonymously. You see totals only after the poll closes, and only if at least 5 people answered.</span>
          </div>
        ) : (
          <p className="small muted">Up to {p?.agora_survey.max_responses ?? 300} answers, open for {p?.agora_survey.duration_days ?? 30} days. Only members who opted in to surveys and whose fields or topics match see it. You never learn who they are. Totals grow by whole groups of people, at least the minimum below, and the newest group is always held back.</p>
        )}
        <div className="field"><label htmlFor="sv-title">Title</label><input id="sv-title" name="title" type="text" defaultValue={initial?.title} maxLength={200} required minLength={3} /></div>
        <div className="field"><label htmlFor="sv-desc">Description</label><textarea id="sv-desc" name="description" defaultValue={initial?.description} maxLength={5000} rows={3} /></div>
      </div>

      {qs.map((q, i) => (
        <QuestionRow key={q.key} q={q} i={i} onChange={(nq) => setQs(qs.map((x) => (x.key === q.key ? nq : x)))} onRemove={() => setQs(qs.filter((x) => x.key !== q.key))} />
      ))}
      <div className="row">
        <button type="button" className="btn btn-sm" disabled={qs.length >= MAX_QUESTIONS} onClick={() => setQs([...qs, blank()])}><Glyph k="question" size="sm" /> Add a question</button>
        <span className="small muted">{qs.length} of {MAX_QUESTIONS}</span>
      </div>

      {audience === "agora" && (
        <div className="card stack" aria-label="Research details">
          <h2>Consent and ethics</h2>
          <div className="field"><label htmlFor="sv-consent">Consent text (what it is for, who sees what, how to withdraw)</label>
            <textarea id="sv-consent" name="consent_text" defaultValue={initial?.consent_text} rows={4} maxLength={10000} required minLength={30} /></div>
          <div className="row">
            <div className="field"><label htmlFor="sv-fields">Fields (comma separated)</label><input id="sv-fields" name="fields" type="text" defaultValue={initial?.targeting.fields?.join(", ")} placeholder="ecology, statistics" /></div>
            <div className="field"><label htmlFor="sv-topics">Topics (comma separated)</label><input id="sv-topics" name="topics" type="text" defaultValue={initial?.targeting.topics?.join(", ")} /></div>
          </div>
          <div className="row">
            <div className="field"><label htmlFor="sv-k">People counted at a time (5 to 100)</label><input id="sv-k" name="min_k" type="number" min={5} max={100} defaultValue={initial?.min_k ?? 10} aria-describedby="sv-k-h" /><span id="sv-k-h" className="hint">While it is open, the first totals appear after twice this many answers.</span></div>
            <div className="field"><label htmlFor="sv-ret">Delete answers this many days after it closes</label><input id="sv-ret" name="retention_days" type="number" min={1} max={1095} defaultValue={initial?.retention_days ?? 365} /></div>
          </div>
          <label className="check"><input type="checkbox" name="raw_export" defaultChecked={initial?.raw_export} /> Let me download anonymous answer rows after it closes (respondents are told before answering)</label>
          <label className="check"><input type="checkbox" checked={approved} onChange={(e) => setApproved(e.target.checked)} /> An ethics board approved this study</label>
          {approved && (
            <div className="row">
              <div className="field"><label htmlFor="sv-board">Board</label><input id="sv-board" name="board" type="text" defaultValue={initial?.ethics.board} required /></div>
              <div className="field"><label htmlFor="sv-proto">Protocol id</label><input id="sv-proto" name="protocol_id" type="text" defaultValue={initial?.ethics.protocol_id} required /></div>
              <div className="field"><label htmlFor="sv-inst">Institution</label><input id="sv-inst" name="institution" type="text" defaultValue={initial?.ethics.institution} /></div>
              <div className="field"><label htmlFor="sv-contact">Contact</label><input id="sv-contact" name="contact" type="text" defaultValue={initial?.ethics.contact} /></div>
            </div>
          )}
          {!initial && <div className="field"><label htmlFor="sv-pay">Pay from</label>
            <Select id="sv-pay" name="pay_group" defaultValue="" options={[{ value: "", label: "My wallet" }, ...(myGroups.data ?? []).filter((g) => g.my_role === "admin").map((g) => ({ value: String(g.id), label: <>{g.name} (group wallet)</> }))]} />
          </div>}
          <label className="check"><input type="checkbox" checked={sponsored} onChange={(e) => setSponsored(e.target.checked)} /> This is sponsored (an ad)</label>
          {sponsored && (
            <>
              <div className="field"><label htmlFor="sv-sponsor">Sponsor name (shown to everyone)</label><input id="sv-sponsor" name="sponsor_name" type="text" defaultValue={initial?.sponsor_name} maxLength={200} required minLength={2} /></div>
              <p className="small muted">Sponsored surveys are labelled &ldquo;Sponsored&rdquo; and reviewed by Agora before they go live. Agora refuses an ad only for direct incitement to violence or illegal content, and refunds it if refused.</p>
            </>
          )}
        </div>
      )}
      <div><button className="btn btn-primary" disabled={busy || !qs.length}>{busy ? "Saving…" : initial ? "Save changes" : "Save draft"}</button></div>
    </form>
  );
}
