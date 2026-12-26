"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ConfirmButton } from "@/components/Confirm";
import { BottomSheet } from "@/components/kit/BottomSheet";
import { SwitchRow } from "@/components/kit/Controls";
import { ErrorLine, Field, FilePick, Next, SealedAt, State, Technical, fileName, useAct, type HashedFile } from "@/components/evidence/parts";
import { PublicNote } from "@/components/evidence/PublicNote";
import s from "@/components/evidence/evidence.module.css";
import { ITEM_LABEL, VISIBILITY_LABEL, ipregistry, type IpRecord, type IpSettings } from "@/lib/api/ipregistry";
import { download } from "@/lib/browserCrypto";
import { formatDay } from "@/lib/format";
import { ContributorFields, LicencePicker, PersonTag, VisibilityFields, seenProblem, toContributors, type Named, type Seen } from "./fields";
import { TrailView } from "./TrailView";
import { licenceName } from "./words";
import { ReportContent } from "@/components/ReportContent";

export function VersionList({ versions }: { versions: { version: number; at: string; note: string }[] }) {
  return <ul className={s.timeline}>{[...versions].reverse().map((v) => <li key={v.version}><strong>Version {v.version}</strong> <span className={s.meta}>{formatDay(v.at)}</span>{v.note && <p className="small flush">{v.note}</p>}</li>)}</ul>;
}

export function NewVersion({ hint, onAdd }: { hint: string; onAdd: (sha: string, note: string) => Promise<unknown> }) {
  const [file, setFile] = useState<HashedFile | null>(null);
  const [note, setNote] = useState("");
  const { busy, error, setError, run } = useAct();
  return (
    <form className="stack" aria-label="Add a version" onSubmit={(e) => { e.preventDefault(); if (!file) return setError("Choose the new file."); void run(() => onAdd(file.sha256, note.trim()), "Version added"); }}>
      <FilePick label="New file" value={file} onChange={setFile} />
      <Field id="ip-vnote" label="What is new (optional)"><input id="ip-vnote" type="text" maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
      <p className="small muted flush">{hint}</p>
      <ErrorLine text={error} />
      <div><button className="btn btn-primary" disabled={busy}>Add version</button></div>
    </form>
  );
}

function EditRecord({ r, settings, onDone }: { r: IpRecord; settings: IpSettings; onDone: (r: IpRecord) => void }) {
  const [title, setTitle] = useState(r.title);
  const [about, setAbout] = useState(r.description);
  const [lic, setLic] = useState(r.license);
  const [custom, setCustom] = useState(r.license_text ?? "");
  const [who, setWho] = useState<Named[]>(r.contributors.map((c) => ({ user_id: c.user_id, name: c.display_name, roles: c.roles.join(", ") })));
  const [safe, setSafe] = useState(r.patent_safe);
  const [read, setRead] = useState(false);
  const words = r.visibility === "public" && (title.trim() !== r.title || about !== r.description || (lic === "custom" ? custom : "") !== (r.license_text ?? ""));
  const { busy, error, setError, run } = useAct();
  return (
    <form className="stack" aria-label="Edit this record" noValidate onSubmit={(e) => {
      e.preventDefault();
      if (!title.trim()) return setError("Give it a name.");
      if (lic === "custom" && !custom.trim()) return setError("Write your terms.");
      if (words && !read) return setError("Read the note about patents and tick the box first.");
      void run(async () => onDone(await ipregistry.edit(r.id, { title: title.trim(), description: about, license: lic, license_text: lic === "custom" ? custom : null, contributors: toContributors(who), patent_safe: safe, ...(words ? { acknowledge_disclosure: read } : {}) })), "Saved");
    }}>
      <Field id="er-t" label="Name"><input id="er-t" type="text" maxLength={300} value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
      <Field id="er-d" label="Description"><textarea id="er-d" rows={3} maxLength={20_000} value={about} onChange={(e) => setAbout(e.target.value)} /></Field>
      <ContributorFields value={who} onChange={setWho} meId={r.owner_id} />
      <LicencePicker name="er-lic" value={lic} onChange={setLic} options={settings.licenses} custom={custom} onCustom={setCustom} />
      {lic !== r.license && <p className="small muted flush">New terms count from now on. What people already received under the old ones usually stays under those.</p>}
      <SwitchRow label="Patent-safe mode" hint="Ask again every time before this becomes public." checked={safe} onChange={(e) => setSafe(e.target.checked)} />
      {words && <PublicNote warning={settings.disclosure_warning} checked={read} onChange={setRead} title="Every member can read the new words" label="I have read this. Show them" />}
      <ErrorLine text={error} />
      <div><button className="btn btn-primary" disabled={busy}>{busy ? "Saving…" : "Save"}</button></div>
    </form>
  );
}

export function VisibilityEditor({ now, warning, onSave, fixedGroup }: { now: Seen; warning: string; onSave: (v: Seen) => Promise<unknown>; fixedGroup?: string | null }) {
  const [v, setV] = useState<Seen>(now);
  const { busy, error, setError, run } = useAct();
  return (
    <form className="stack" aria-label="Who can see it" onSubmit={(e) => { e.preventDefault(); const bad = seenProblem(v, now.visibility); if (bad) return setError(bad); void run(() => onSave(v), "Saved"); }}>
      <VisibilityFields value={v} onChange={setV} warning={warning} was={now.visibility} name="ip-vis-edit" fixedGroup={fixedGroup} />
      {now.visibility === "public" && v.visibility !== "public" && <p className="small muted flush">People may already have seen or copied it. Hiding it now does not undo that it was published.</p>}
      <ErrorLine text={error} />
      <div><button className="btn btn-primary" disabled={busy}>Save</button></div>
    </form>
  );
}

export function RecordDetail({ r, settings, onChange }: { r: IpRecord; settings: IpSettings; onChange: (r: IpRecord) => void }) {
  const router = useRouter();
  const [sheet, setSheet] = useState<null | "edit" | "see" | "version">(null);
  const { busy, error, run } = useAct();
  const done = (x: IpRecord) => { onChange(x); setSheet(null); };
  const save = () => run(async () => download(new Blob([JSON.stringify(await ipregistry.exportRecord(r.id), null, 2)], { type: "application/json" }), fileName(r.title, "-record.json")));
  return (
    <div className="stack">
      {r.my_answer_needed && (
        <section className="card stack" aria-label="Your answer">
          <Next>{r.owner_name} says you worked on this. If that is right, confirm it. If not, take your name off. Others do not see your name here until you confirm.</Next>
          <div className={s.actions}>
            <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void run(async () => onChange(await ipregistry.confirm(r.id)), "Confirmed")}>Yes, that was me</button>
            <ConfirmButton label="Take my name off" className="" yesLabel="Take it off" question="Take your name off this record?" onConfirm={async () => { if (await run(() => ipregistry.leave(r.id), "Your name is off the record")) router.push("/ip-registry"); }} /></div>
        </section>)}
      <section className="card stack" aria-label="About this record">
        {r.description && <p className={s.text}>{r.description}</p>}
        <div><ReportContent surface="ipregistry:record" id={r.id} what="this record" mine={r.is_owner} /></div>
        <dl className="kv">
          <div><dt>Kind</dt><dd>{ITEM_LABEL[r.kind]}</dd></div>
          <div><dt>Registered by</dt><dd>{r.is_owner ? "You" : r.owner_name}</dd></div>
          {r.timestamp && <div><dt>File sealed</dt><dd><SealedAt at={r.timestamp.at} />{r.version > 1 ? ` (version ${r.version})` : ""}</dd></div>}
          <div><dt>Terms</dt><dd>{licenceName(r.license)}{r.license === "custom" && r.license_text && <p className={`${s.text} small`} style={{ marginTop: 4 }}>{r.license_text}</p>}</dd></div>
          {r.is_owner && <div><dt>Who can see it</dt><dd>{VISIBILITY_LABEL[r.visibility]}{r.patent_safe ? ". Patent-safe mode is on" : ""}</dd></div>}
        </dl>
        <ErrorLine text={error} />
        <div className={s.actions}>
          {r.is_owner && <><button type="button" className="btn" onClick={() => setSheet("version")}>Add a new version</button><button type="button" className="btn" onClick={() => setSheet("edit")}>Edit</button><button type="button" className="btn" onClick={() => setSheet("see")}>Who can see it</button></>}
          {r.can_export && <><Link className="btn" href={`/ip-registry/records/${encodeURIComponent(r.id)}/certificate`}>Page to print</Link><button type="button" className="btn" disabled={busy} onClick={() => void save()}>Download with proof</button></>}
        </div>
        <Technical rows={[["Fingerprint of the file (SHA-256)", r.sha256]]} />
      </section>
      {(r.contributors.length > 0 || r.waiting_contributors > 0) && (
        <section className="card stack" aria-label="Who worked on it"><h2 className="flush">Who worked on it</h2>
          <ul className={s.people}>{r.contributors.map((c, i) => <li key={i} className={s.person} style={{ flexWrap: "wrap" }}><span>{c.display_name}{c.roles.length > 0 && <span className="muted small"> · {c.roles.join(", ")}</span>}</span><PersonTag state={c.state} /></li>)}</ul>
          {!r.can_export && r.waiting_contributors > 0 && <p className="small muted flush">{r.waiting_contributors} more {r.waiting_contributors === 1 ? "person has" : "people have"} been named and not confirmed yet.</p>}</section>)}
      {!!r.ledger_contributions?.length && (
        <section className="card stack" aria-label="Logged work"><h2 className="flush">Logged work</h2><p className="small muted flush">From the group&rsquo;s contribution ledger. Only people in that group see it here.</p>
          <ul className={s.timeline}>{r.ledger_contributions.map((x) => <li key={x.id}>{x.description || "Work"} <span className={s.meta}>{formatDay(x.date)}</span> {x.status === "confirmed" && <State tone="ok" k="done">Confirmed</State>}</li>)}</ul></section>)}
      {r.versions && r.versions.length > 1 && <section className="card stack" aria-label="Versions"><h2 className="flush">Versions</h2><VersionList versions={r.versions} /></section>}
      <TrailView id={r.id} title={r.title} stamp={r.version} canExport={r.can_export} titlesOn={settings.titles_enabled} />
      {r.is_owner && <section className="card stack" aria-label="Delete"><h2 className="flush">Delete this record</h2><p className="small muted flush">The page goes for everyone. The bare fingerprint stays in Agora&rsquo;s log, without your name. Download the record first if you may need it.</p>
        <div><ConfirmButton label="Delete" yesLabel="Delete for good" question="Delete it? This cannot be undone." onConfirm={async () => { if (await run(() => ipregistry.remove(r.id), "Deleted")) router.push("/ip-registry"); }} /></div></section>}
      <p className="small muted">{r.statement}</p>
      <BottomSheet open={sheet === "edit"} onClose={() => setSheet(null)} title="Edit this record" width={600}><EditRecord r={r} settings={settings} onDone={done} /></BottomSheet>
      <BottomSheet open={sheet === "see"} onClose={() => setSheet(null)} title="Who can see it" width={560}>
        <VisibilityEditor now={{ visibility: r.visibility, group_id: r.group_id ?? "", understood: false }} warning={settings.disclosure_warning}
          onSave={async (v) => done(await ipregistry.setVisibility(r.id, { visibility: v.visibility, group_id: v.group_id || null, ...(v.visibility === "public" ? { acknowledge_disclosure: r.visibility === "public" || v.understood } : {}) }))} /></BottomSheet>
      <BottomSheet open={sheet === "version"} onClose={() => setSheet(null)} title="Add a new version" width={560}>
        <NewVersion hint="The earlier version and its time stay on the page." onAdd={async (sha, note) => done(await ipregistry.addVersion(r.id, sha, note))} /></BottomSheet>
    </div>
  );
}
