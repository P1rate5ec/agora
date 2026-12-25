"use client";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { CardTitle, Select } from "@/components/kit";
import { StatusTag } from "@/components/ui";
import { When } from "@/lib/format/When";
import { replications, type Replication, type ReplicationRow, type SubjectKind } from "@/lib/api/missingpiece";
import { PersonLink, PlainText, useAct } from "./common";

export const SUBJECT_LABELS: Record<SubjectKind, string> = { paper: "Paper", post: "Agora post", registry: "Registry record" };

export function ReplicationStatus({ c }: { c: Replication }) {
  if (c.badges.length) return <StatusTag status="confirmed" label="Replicated" />;
  return <StatusTag status={c.status} label={c.status === "open" ? "Open" : "Closed"} />;
}

export function ReplicationCard({ c }: { c: ReplicationRow }) {
  return (
    <article className="card mp-card">
      <div className="mp-card-head">
        <CardTitle as="h2"><Link href={`/replicate/${encodeURIComponent(c.id)}`}>{c.title}</Link></CardTitle>
        <ReplicationStatus c={c} />
      </div>
      <p className="mp-meta">{SUBJECT_LABELS[c.subject_kind] ?? "Result"} · posted by {c.mine ? "you" : <PersonLink id={c.owner_id} name={c.owner_name} />} · <When at={c.created_at} /></p>
      <PlainText text={c.description} clamp />
      <p className="mp-meta">{c.results === 0 ? "No report yet" : c.results === 1 ? "1 report" : `${c.results} reports`}. {c.agreeing} of {c.required_agreeing} independent replications.
        {c.reported_by_me && " You reported on it."}</p>
    </article>
  );
}

const SUBJECT_HINT: Record<SubjectKind, string> = { paper: "Its DOI, for example 10.1000/xyz123", post: "The link or id of the post", registry: "The id of the registry record" };

export function NewReplication({ onDone }: { onDone: (id: string) => void }) {
  const [kind, setKind] = useState<SubjectKind>("paper");
  const [subject, setSubject] = useState("");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [code, setCode] = useState("");
  const [data, setData] = useState("");
  const [need, setNeed] = useState("2");
  const [err, setErr] = useState<string | null>(null);
  const [busy, act] = useAct();
  function submit(e: FormEvent) {
    e.preventDefault();
    if (!title.trim() || !subject.trim()) return setErr("Say what the finding is and which work it comes from.");
    if ([code, data].some((u) => u.trim() && !/^https?:\/\//i.test(u.trim()))) return setErr("Links must start with https://");
    setErr(null);
    void act(async () => {
      const c = await replications.create({ subject_kind: kind, subject_id: subject.trim(), title: title.trim(), description: description.trim(), code_url: code.trim(), data_url: data.trim(), required_agreeing: Number(need) });
      onDone(c.id);
    }, "Posted. Anyone but you can report a result.");
  }
  return (
    <form className="mp-form" onSubmit={submit} aria-label="Ask for a replication" noValidate>
      <div className="field"><label htmlFor="rp-title">The finding, in one line</label>
        <input id="rp-title" name="title" value={title} maxLength={300} required onChange={(e) => setTitle(e.target.value)} placeholder="Warming moves blooms eleven days earlier" /></div>
      <div className="mp-two">
        <div className="field"><label htmlFor="rp-kind">Where is it from?</label>
          <Select id="rp-kind" value={kind} onChange={(v) => setKind(v as SubjectKind)} options={Object.entries(SUBJECT_LABELS).map(([value, label]) => ({ value, label }))} /></div>
        <div className="field"><label htmlFor="rp-id">Which one?</label>
          <input id="rp-id" name="subject_id" value={subject} maxLength={128} required onChange={(e) => setSubject(e.target.value)} aria-describedby="rp-id-h" autoComplete="off" />
          <span className="hint" id="rp-id-h">{SUBJECT_HINT[kind]}</span></div>
      </div>
      <div className="field"><label htmlFor="rp-desc">What exactly should be repeated?</label>
        <textarea id="rp-desc" rows={5} value={description} maxLength={5000} onChange={(e) => setDescription(e.target.value)} placeholder="The figure or claim, the method, and what counts as the same result" /></div>
      <div className="mp-two">
        <div className="field"><label htmlFor="rp-code">Code (optional)</label><input id="rp-code" type="url" value={code} maxLength={1000} onChange={(e) => setCode(e.target.value)} placeholder="https://" /></div>
        <div className="field"><label htmlFor="rp-data">Data (optional)</label><input id="rp-data" type="url" value={data} maxLength={1000} onChange={(e) => setData(e.target.value)} placeholder="https://" /></div>
      </div>
      <div className="field"><label htmlFor="rp-need">How many independent replications are enough?</label>
        <Select id="rp-need" value={need} onChange={setNeed} options={[2, 3, 4, 5].map((n) => ({ value: String(n), label: String(n) }))} />
        <span className="hint">Independent means: no papers together with you. Reports by co-authors are shown, but do not count.</span></div>
      {err && <p className="mp-err" role="alert">{err}</p>}
      <div className="mp-acts"><button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Posting…" : "Post the challenge"}</button></div>
    </form>
  );
}
