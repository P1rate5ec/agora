"use client";
import { useEffect, useRef, useState, type ChangeEvent, type FormEvent } from "react";
import { Select, SwitchRow } from "@/components/kit";
import { anomaly, type AnomalyEntry, type AnomalyInput, type AnomalyOptions } from "@/lib/api/anomaly";
import { Normaliser } from "@/lib/anomaly/normalise";
import { build, ownCopy, scramble, type AnomalyFacts } from "@/lib/anomaly/signature";
import "@/styles/anomaly.css";
import { clearDraft, draftOf, EMPTY, FACTS, keepDraft, keptDraft, readCopy, REQUIRED, type Draft } from "./draft";
import { DIRECTIONS, errText, FACT_LABELS } from "./words";

type Text = Exclude<keyof Draft, "seek_match" | "compare_meaning" | "scrambled">;
const PROBLEMS: Record<(typeof REQUIRED)[number], string> = {
  system: "Say what you studied.", method: "Say how you measured it.", quantity: "Say what you measured.",
  direction: "Pick the choice that fits best.", expected: "Say what you expected.", observed: "Say what you saw.",
};

/** Logs a result or changes one. `copy` is given for a scrambled entry: the member's own readable copy, which only
 * this device has. */
export function EntryForm({ editing, options, groups, onSaved, onCancel }: {
  editing?: AnomalyEntry; options: AnomalyOptions; groups: { id: string; name: string }[];
  onSaved: (e: AnomalyEntry, copy?: string) => void; onCancel: () => void;
}) {
  const [d, setD] = useState<Draft>(() => (editing ? draftOf(editing) : keptDraft() ?? EMPTY));
  const [tried, setTried] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [fileNote, setFileNote] = useState<string | null>(null);
  const form = useRef<HTMLFormElement>(null);
  useEffect(() => { if (!editing) keepDraft(d); }, [d, editing]);

  const set = <K extends keyof Draft>(k: K, v: Draft[K]) => setD((x) => ({ ...x, [k]: v }));
  // A scrambled entry comes back without its words: nothing to check until the member starts writing them again.
  const factsNeeded = !(editing?.mode === "hash_only") || FACTS.some((k) => d[k].trim());
  const problems: Partial<Record<Text, string>> = {};
  if (factsNeeded) for (const k of REQUIRED) if (!d[k].trim()) problems[k] = PROBLEMS[k];
  if (d.scrambled && !d.label.trim()) problems.label = "Give it a name, so that you can find it again.";
  const problem = (k: Text) => (tried ? problems[k] : undefined);

  async function body(): Promise<{ input: AnomalyInput; copy?: string }> {
    const facts = Object.fromEntries(FACTS.map((k) => [k, d[k].trim()])) as unknown as AnomalyFacts;
    const settings: AnomalyInput = { label: d.label.trim(), seek_match: d.seek_match };
    if (!d.scrambled) {
      return { input: { ...facts, ...settings, free_text: d.free_text.trim(), group_id: d.group_id || null, compare_meaning: options.meaning && d.compare_meaning } };
    }
    if (!factsNeeded) return { input: settings };
    const signature = await scramble(build(new Normaliser(await anomaly.vocabulary()), facts));
    const copy = await ownCopy({ ...facts, label: d.label.trim(), free_text: d.free_text.trim() });
    return { input: { ...settings, signature, sha256: copy.sha256 }, copy: copy.text };
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setErr(null);
    setTried(true);
    if (Object.keys(problems).length) {
      // After the error texts are on the page: go to the first field that needs something.
      requestAnimationFrame(() => {
        const first = form.current?.querySelector<HTMLElement>("[data-problem=true]");
        (first?.querySelector<HTMLElement>("input, textarea") ?? first)?.focus();
      });
      return;
    }
    setBusy(true);
    try {
      const { input, copy } = await body();
      const out = editing ? await anomaly.update(editing.id, input)
        : await anomaly.create({ ...input, mode: d.scrambled ? "hash_only" : "server" });
      if (!editing) clearDraft();
      onSaved(out, copy);
    } catch (ex) {
      setErr(errText(ex, "That was not saved. Please try again."));
    } finally {
      setBusy(false);
    }
  }

  async function openCopy(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const found = file.size < 200_000 ? readCopy(await file.text()) : null;
    if (found) setD((x) => ({ ...x, ...found }));
    setFileNote(found ? "Your copy is open below. It was not sent anywhere." : "That file is not a copy saved from the Anomaly Drawer.");
  }

  function field(k: Text, opts: { label?: string; hint?: string; example?: string; rows?: number; max?: number } = {}) {
    const fid = `an-${k}`;
    const bad = problem(k);
    const about = [bad && `${fid}-e`, opts.hint && `${fid}-h`].filter(Boolean).join(" ") || undefined;
    const props = { id: fid, value: d[k], maxLength: opts.max ?? 300, placeholder: opts.example, "aria-invalid": bad ? true : undefined,
      "aria-describedby": about, onChange: (e: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => set(k, e.target.value) };
    return (
      <div className="field" data-problem={!!bad}>
        <label htmlFor={fid}>{opts.label ?? FACT_LABELS[k as keyof AnomalyFacts]}</label>
        {opts.rows ? <textarea rows={opts.rows} {...props} /> : <input autoComplete="off" {...props} />}
        {bad && <span id={`${fid}-e`} className="hint q-field-err">{bad}</span>}
        {opts.hint && <span id={`${fid}-h`} className="hint">{opts.hint}</span>}
      </div>
    );
  }

  const [from, to] = options.wait_days;
  return (
    <form ref={form} className="stack an-form" onSubmit={submit} noValidate aria-label={editing ? "Change this result" : "Log a result"}>
      {editing?.mode === "hash_only" && (
        <div className="notice stack">
          <span>The words of this entry are not on Agora. To change what it says, open the copy you saved, or write it again. To change
            only its name or settings, leave the facts empty.</span>
          <div className="field">
            <label htmlFor="an-file">Open my copy</label>
            <input id="an-file" type="file" accept=".json,application/json" onChange={openCopy} />
          </div>
          {fileNote && <span role="status">{fileNote}</span>}
        </div>
      )}

      <section className="card stack" aria-labelledby="an-s1">
        <h2 id="an-s1">1. What you were looking at</h2>
        {field("system", { example: "Zebrafish embryos, 2 days old", hint: "The species, material, machine or program. Be exact: this has to fit for a match." })}
        {field("quantity", { example: "Heart rate", hint: "One thing only. Log a second surprise as its own entry." })}
        {field("method", { example: "Counting beats in microscope videos" })}
        {field("other_names", { label: "Other names for it (optional)", example: "Danio rerio; heartbeat, pulse", hint: "Abbreviations and other words people use. They help us find someone who words it differently." })}
      </section>

      <section className="card stack" aria-labelledby="an-s2">
        <h2 id="an-s2">2. What was odd</h2>
        <fieldset className="field" data-problem={!!problem("direction")} aria-describedby={problem("direction") ? "an-direction-e" : undefined}>
          <legend>{FACT_LABELS.direction}</legend>
          <div className="an-choices">
            {options.directions.map((v) => (
              <label key={v} className="check"><input type="radio" name="an-direction" value={v} checked={d.direction === v} onChange={() => set("direction", v)} /> {DIRECTIONS[v]}</label>
            ))}
          </div>
          {problem("direction") && <span id="an-direction-e" className="hint q-field-err">{problem("direction")}</span>}
        </fieldset>
        {field("expected", { rows: 2, max: 2000, example: "The heart slows down in cold water" })}
        {field("observed", { rows: 3, max: 2000, example: "The heart sped up within a minute and stayed fast", hint: "One or two plain sentences. No names of people or projects." })}
        {field("magnitude", { label: "How big the surprise was (optional)", max: 200, example: "30% or 2 times or 15 mmHg" })}
        {field("conditions", { label: "The conditions (optional)", rows: 2, max: 2000, example: "Water at 18 °C, in the dark, no drug", hint: "Temperature, dose, time, settings: anything someone would need to see the same thing." })}
      </section>

      <section className="card stack" aria-labelledby="an-s3">
        <h2 id="an-s3">3. For you</h2>
        {field("label", { label: d.scrambled ? "Name of this entry" : "Name of this entry (optional)", max: 120, example: "Cold water puzzle",
          hint: d.scrambled ? "Agora can read this name. Do not put the finding in it." : "Only shown to you, and to your group if you share it." })}
        {field("free_text", { label: "Private notes (optional)", rows: 3, max: 10000,
          hint: d.scrambled ? "Goes only into the copy you save. Not sent to Agora." : "Only you can read these, even when you share the entry with a group. Never compared with anyone's." })}
        {!d.scrambled && groups.length > 0 && (
          <div className="field">
            <label htmlFor="an-group">Share with a group (optional)</label>
            <Select id="an-group" value={d.group_id} onChange={(v) => set("group_id", v)}
              options={[{ value: "", label: "Nobody, only me" }, ...groups.map((g) => ({ value: g.id, label: g.name }))]} />
            <span className="hint">Everyone in that group can read the entry, with your name. Your private notes stay with you.</span>
          </div>
        )}
      </section>

      <section className="card stack" aria-labelledby="an-s4">
        <h2 id="an-s4">4. Finding someone who saw the same</h2>
        <SwitchRow label="Compare with other people's results" checked={d.seek_match} onChange={(e) => set("seek_match", e.target.checked)}
          hint={`Starts ${from} to ${to} days after you save. If someone fits, you are both told only that a similar result exists, and each asked whether to be introduced.`} />
        {options.meaning && !d.scrambled && (
          <SwitchRow label="Also compare the meaning of my sentences" checked={d.compare_meaning} disabled={!d.seek_match}
            onChange={(e) => set("compare_meaning", e.target.checked)}
            hint="A language model on Agora's own servers reads what you saw, measured and expected. Nothing is sent to another company or used for training." />
        )}
        {!editing && (
          <SwitchRow label="Keep my words on this device" checked={d.scrambled} onChange={(e) => set("scrambled", e.target.checked)}
            hint="Agora gets a code for each word instead of your sentences. We cannot read the text, but someone with our database could still find single words by trying a dictionary. The direction, sizes, numbers and the name above stay readable. You save the only full copy yourself." />
        )}
      </section>

      {err && <p role="alert" className="alert alert-error">{err}</p>}
      <div className="row an-acts">
        <button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Saving…" : editing ? "Save changes" : "Put it in the drawer"}</button>
        <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>
      </div>
      {editing && <p className="small muted">New facts start the waiting time again, and end any match this entry had.</p>}
    </form>
  );
}
