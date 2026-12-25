"use client";
import { useRouter } from "next/navigation";
import { useRef, useState, type FormEvent } from "react";
import { houseExam, parseRunnerFile, type Endpoint, type ExamDetail, type ModelChoice } from "@/lib/api/houseExam";
import { useApi } from "@/lib/useApi";
import { AskButton, ConfirmButton } from "@/components/Confirm";
import { Async } from "@/components/ui";
import { BottomSheet, CardTitle, Select, SwitchRow, toast } from "@/components/kit";
import { plural, sentence, useAct } from "./parts";

function AddModel({ examId, onAdded, onClose }: { examId: string; onAdded: () => void; onClose: () => void }) {
  const [style, setStyle] = useState<"openai" | "anthropic">("openai");
  const { busy, act, error } = useAct();
  async function submit(ev: FormEvent<HTMLFormElement>) {
    ev.preventDefault();
    const fd = new FormData(ev.currentTarget);
    const s = (k: string) => String(fd.get(k) ?? "").trim();
    if (await act(() => houseExam.addEndpoint(examId, { label: s("label"), api_style: style, base_url: s("base_url"), model: s("model"), api_key: s("api_key") }), "Added. Test it, then allow it to see the questions.")) onAdded();
  }
  return (
    <form className="stack" onSubmit={submit} aria-label="Connect a model" autoComplete="off">
      <p className="small muted">For a model your group reaches over the internet with its own key. For one inside your own network, use &ldquo;A model on our own server&rdquo; instead.</p>
      {error}
      <div className="field"><label htmlFor="md-l">Name in your group</label><input id="md-l" name="label" type="text" required maxLength={120} placeholder="Our department's model" /></div>
      <div className="field"><label htmlFor="md-u">Web address</label><input id="md-u" name="base_url" type="url" required maxLength={300} placeholder="https://models.example.org/v1" />
        <span className="small muted">It must start with https:// and be reachable from the internet.</span></div>
      <div className="field"><label htmlFor="md-m">Model name at that address</label><input id="md-m" name="model" type="text" required maxLength={120} /></div>
      <div className="field"><label htmlFor="md-s">How it is called</label><Select id="md-s" value={style} onChange={(v) => setStyle(v as "openai" | "anthropic")} options={[{ value: "openai", label: "OpenAI style (most servers)" }, { value: "anthropic", label: "Anthropic style" }]} /></div>
      <div className="field"><label htmlFor="md-k">Access key (if it needs one)</label><input id="md-k" name="api_key" type="password" maxLength={200} autoComplete="new-password" />
        <span className="small muted">Stored encrypted. Nobody can read it again, not even you.</span></div>
      <div className="row"><button className="btn btn-primary" disabled={busy}>{busy ? "Saving…" : "Add model"}</button><button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button></div>
    </form>
  );
}

function OwnModel({ examId, ep, onChange }: { examId: string; ep: Endpoint; onChange: () => void }) {
  const { busy, act, error } = useAct();
  const [said, setSaid] = useState<{ ok: boolean; message: string } | null>(null);
  return (
    <li className="card stack">
      <div><strong>{ep.label}</strong><p className="small muted ait-text">{ep.model} at {ep.base_url}{ep.has_key ? " · key stored" : " · no key"}</p></div>
      {error}
      <p role="status" className={said && !said.ok ? "alert alert-warning" : "small"}>{said ? (said.ok ? "It answers." : sentence(said.message)) : ""}</p>
      <div className="row">
        <button type="button" className="btn btn-sm" disabled={busy} onClick={async () => { const r = await act(() => houseExam.checkEndpoint(examId, ep.id)); if (r) setSaid(r); }}>{busy ? "Testing…" : "Test"}</button>
        <ConfirmButton label="Remove" question="Remove this model from every exam of the group? Its key is erased. Finished runs stay." yesLabel="Remove" onConfirm={async () => { if (await act(() => houseExam.removeEndpoint(examId, ep.id).then(() => true), "Removed.")) onChange(); }} />
      </div>
    </li>
  );
}

/** Models inside the group's own network: take the questions there, bring the results back. */
function OwnServer({ exam, onUploaded }: { exam: ExamDetail; onUploaded: (runId: string) => void }) {
  const file = useRef<HTMLInputElement>(null);
  const { busy, act, error } = useAct();
  async function download() {
    const bundle = await act(() => houseExam.download(exam.id), "Downloaded. Keep this file on your server only.");
    if (!bundle) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(bundle, null, 1)], { type: "application/json" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: "bundle.json" });
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 10_000);
  }
  async function upload(f: File | undefined) {
    if (!f) return;
    const r = await act(async () => houseExam.upload(exam.id, parseRunnerFile(await f.text())), "Results added.");
    if (file.current) file.current.value = "";
    if (r) onUploaded(r.id);
  }
  return (
    <section className="card stack" aria-labelledby="os-h">
      <CardTitle as="h2"><span id="os-h">Run it on your own server</span></CardTitle>
      {error}
      <ol className="ait-steps">
        <li>Download the questions onto your server. The file holds the questions and right answers, so treat it as private. It works for 14 days and one upload.</li>
        <li>Run the exam runner there. It is in Agora&rsquo;s public code, in the folder infra/exam-runner, with instructions.</li>
        <li>Upload the results file it writes.</li>
      </ol>
      <div className="row">
        <button type="button" className="btn btn-sm" disabled={busy || !exam.questions.approved} onClick={() => void download()}>Download questions</button>
        <button type="button" className="btn btn-sm" disabled={busy} onClick={() => file.current?.click()}>Upload results</button>
        <input ref={file} type="file" accept=".json,application/json" hidden aria-label="Results file" onChange={(ev) => void upload(ev.target.files?.[0])} />
      </div>
      {!exam.questions.approved && <p className="small muted">There is no approved question to download yet.</p>}
    </section>
  );
}

export function Models({ exam, onChange, onUploaded }: { exam: ExamDetail; onChange: () => void; onUploaded: (runId: string) => void }) {
  const router = useRouter();
  const { busy, act, error } = useAct();
  const [adding, setAdding] = useState(false);
  const own = useApi(() => (exam.is_admin ? houseExam.endpoints(exam.id) : Promise.resolve([])), [exam.id, exam.is_admin]);
  const known = exam.models.map((m) => m.id);
  async function allow(m: ModelChoice, on: boolean) {
    const next = on ? [...exam.approved_providers, m.id] : exam.approved_providers.filter((p) => p !== m.id);
    if (await act(() => houseExam.approve(exam.id, next.filter((p) => known.includes(p))).then(() => true), on ? `${m.name} may now see the questions.` : `${m.name} may no longer see the questions.`)) onChange();
  }
  const changed = () => { own.reload(); onChange(); };
  return (
    <div className="stack">
      <section className="card stack" aria-labelledby="mo-h">
        <CardTitle as="h2"><span id="mo-h">Who may see the questions</span></CardTitle>
        <p className="small muted">{exam.is_admin ? "Only models you turn on here can be used for a run, and the person who starts a run agrees again each time. A model that has seen the questions cannot unsee them." : "Group admins decide this."}</p>
        {error}
        {exam.models.map((m) => (exam.is_admin ? (
          <SwitchRow key={m.id} label={m.name} hint={m.why_not ? `Not available: ${m.why_not}.` : undefined} checked={m.approved} disabled={busy || (!m.available && !m.approved)} onChange={(ev) => void allow(m, ev.target.checked)} />
        ) : (
          <div key={m.id} className="spread"><span>{m.name}{m.why_not && <span className="small muted"> · not available: {m.why_not}</span>}</span><span className="tag">{m.approved ? "Allowed" : "Not allowed"}</span></div>
        )))}
      </section>
      {exam.is_admin && (
        <section className="stack" aria-labelledby="ow-h">
          <div className="spread"><h2 id="ow-h" className="kit-card-title">Models you connected</h2><button type="button" className="btn btn-sm" onClick={() => setAdding(true)}>Connect a model</button></div>
          <Async state={own}>{(rows) => rows.length === 0 ? <p className="small muted">None yet.</p> : <ul className="ait-list" aria-label="Models you connected">{rows.map((ep) => <OwnModel key={ep.id} examId={exam.id} ep={ep} onChange={changed} />)}</ul>}</Async>
        </section>
      )}
      {exam.models.some((m) => m.kind === "group_server" && m.approved) && <OwnServer exam={exam} onUploaded={onUploaded} />}
      <section className="card stack" aria-labelledby="ex-h">
        <CardTitle as="h2"><span id="ex-h">This exam</span></CardTitle>
        <p className="small muted">{exam.store_kind === "group_server" ? "The questions are kept encrypted on your group's own server. Agora holds the key." : "The questions are kept encrypted on Agora."}</p>
        <div className="row">
          <AskButton label="Rename" prompt="New name" submitLabel="Save" required onSubmit={async (t) => { if (await act(() => houseExam.rename(exam.id, t).then(() => true), "Renamed.")) onChange(); }} />
          {exam.is_admin && <ConfirmButton label="Delete exam" question={`Delete ${plural(exam.questions.approved + exam.questions.draft, "question")}, all answers and all results for good?`} yesLabel="Delete" onConfirm={async () => { if (await act(() => houseExam.remove(exam.id).then(() => true))) { toast("The exam is deleted."); router.push("/house-exam"); } }} />}
        </div>
      </section>
      <BottomSheet open={adding} onClose={() => setAdding(false)} title="Connect a model"><AddModel examId={exam.id} onClose={() => setAdding(false)} onAdded={() => { setAdding(false); changed(); }} /></BottomSheet>
    </div>
  );
}
