"use client";
// The data your groups offer. Files are added here by an admin; members outside the group only see title and description.
import { useState } from "react";
import { traveling, type Dataset, type TravelingInfo } from "@/lib/api/traveling";
import type { Group } from "@/lib/api/groups";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { EmptyState, SwitchRow } from "@/components/kit";
import { ActionError, sizeText, useAction } from "@/components/trustchecks/parts";
import { InviteLink, MySide, useMyGroups } from "@/components/trustchecks/PartyPicker";
import { ReportContent } from "@/components/ReportContent";

const NAME = /^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$/;

export function Datasets({ info }: { info: TravelingInfo }) {
  const mine = useMyGroups();
  const sets = useApi(async () => (await traveling.datasets()).filter((d) => d.mine), []);
  const [adding, setAdding] = useState(false);
  const put = (d: Dataset) => sets.setData((all) => ((all ?? []).some((x) => x.dataset_id === d.dataset_id) ? all!.map((x) => (x.dataset_id === d.dataset_id ? d : x)) : [d, ...(all ?? [])]));
  const admins = mine.data ?? [];
  return (
    <div className="stack">
      {adding ? <DatasetForm mine={admins} onCancel={() => setAdding(false)} onSaved={(d) => { put(d); setAdding(false); }} />
        : admins.length > 0 && info.available && !!sets.data?.length && <div><button type="button" className="btn btn-primary" onClick={() => setAdding(true)}>Offer data</button></div>}
      <Async state={sets} skeleton="card" empty={(d) => !d.length && !adding}
        emptyState={<EmptyState glyph="travel" title="Your groups offer no data yet" text={admins.length ? "Offer data here. Others can then send code to it, and your group decides about every request and every result." : "Only an admin of a group can offer its data."} actions={admins.length && info.available ? [{ label: "Offer data", onClick: () => setAdding(true) }] : []} />}>
        {(list) => <>{list.map((d) => <DatasetCard key={d.dataset_id} d={d} info={info} mine={admins} onChange={put} onGone={() => sets.setData((all) => (all ?? []).filter((x) => x.dataset_id !== d.dataset_id))} />)}</>}
      </Async>
      <InviteLink path="/traveling-analysis" mine={admins} />
    </div>
  );
}

function DatasetForm({ mine, d, onSaved, onCancel }: { mine: Group[]; d?: Dataset; onSaved: (d: Dataset) => void; onCancel: () => void }) {
  const [group, setGroup] = useState(d?.owner_group_id ?? (mine.length === 1 ? mine[0]!.id : ""));
  const [title, setTitle] = useState(d?.title ?? "");
  const [text, setText] = useState(d?.description ?? "");
  const [listed, setListed] = useState(d?.listed ?? true);
  const { busy, error, act, setError } = useAction();
  const save = async () => {
    if (!group) return setError("Choose your group.");
    if (!title.trim()) return setError("Give it a title.");
    const body = { title: title.trim(), description: text.trim(), listed };
    await act(async () => onSaved(d ? await traveling.updateDataset(d.dataset_id, body) : await traveling.createDataset({ owner_group_id: group, ...body })), "Saved");
  };
  return (
    <form className="card stack" aria-label={d ? "Change this data" : "Offer data"} onSubmit={(e) => { e.preventDefault(); void save(); }}>
      {!d && <div className="field"><label htmlFor="ds-group">Group that owns the data</label><MySide id="ds-group" mine={mine} value={group} onChange={setGroup} /></div>}
      <div className="field"><label htmlFor="ds-title">Title</label><input id="ds-title" value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} placeholder="Reader survey 2025" /></div>
      <div className="field"><label htmlFor="ds-text">What is in it: file names, columns, what each means</label><textarea id="ds-text" rows={4} maxLength={4000} value={text} onChange={(e) => setText(e.target.value)} />
        <p className="small muted">People write their code from this description, so be exact. Do not put real rows in it.</p></div>
      <SwitchRow label="Show it to people outside the group" hint="They see the title and this description, never the files." checked={listed} onChange={(e) => setListed(e.target.checked)} />
      <ActionError error={error} />
      <div className="row"><button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Saving…" : "Save"}</button><button type="button" className="btn" onClick={onCancel}>Cancel</button></div>
    </form>
  );
}

function DatasetCard({ d, info, mine, onChange, onGone }: { d: Dataset; info: TravelingInfo; mine: Group[]; onChange: (d: Dataset) => void; onGone: () => void }) {
  const [editing, setEditing] = useState(false);
  const [state, setState] = useState("");
  const { busy, error, act } = useAction();
  const add = (list: FileList | null) => act(async () => {
    const files = [...(list ?? [])];
    for (const f of files) {
      if (!NAME.test(f.name)) throw new Error(`Rename "${f.name}": use letters, digits, dots, dashes and underscores, without spaces.`);
      if (f.size > info.max_file_bytes) throw new Error(`"${f.name}" is ${sizeText(f.size)}. One file can be at most ${sizeText(info.max_file_bytes)} here.`);
      if (!f.size) throw new Error(`"${f.name}" is empty.`);
    }
    try {
      for (const [i, f] of files.entries()) {
        setState(`Uploading ${i + 1} of ${files.length}: ${f.name}`);
        onChange(await traveling.addDatasetFile(d.dataset_id, f.name, f));
      }
    } finally {
      setState("");
    }
  });
  if (editing) return <DatasetForm mine={mine} d={d} onCancel={() => setEditing(false)} onSaved={(n) => { onChange(n); setEditing(false); }} />;
  return (
    <article className="card stack">
      <div className="spread"><h2 className="kit-card-title" style={{ overflowWrap: "anywhere" }}>{d.title}</h2>
        <span className="tag">{!d.ready ? "No files yet" : d.listed ? "Offered to others" : "Only your group sees it"}</span></div>
      <p className="small muted">{d.group_name}</p>
      {d.description && <p style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{d.description}</p>}
      <div><ReportContent surface="travelinganalysis:dataset" id={d.dataset_id} what="this dataset" mine={d.mine} /></div>
      {!!d.files?.length && (
        <ul className="stack" aria-label={`Files in ${d.title}`} style={{ listStyle: "none", padding: 0, margin: 0 }}>
          {d.files.map((f) => (
            <li key={f.name} className="spread small"><span style={{ overflowWrap: "anywhere" }}>{f.name} ({sizeText(f.size)})</span>
              {d.can_edit && <ConfirmButton label="Remove" question={`Delete ${f.name} from Agora?`} yesLabel="Yes, delete" disabled={busy} onConfirm={async () => { await act(async () => onChange(await traveling.removeDatasetFile(d.dataset_id, f.name))); }} />}</li>
          ))}
        </ul>
      )}
      {d.can_edit && (
        <>
          {info.available && <div className="field"><label htmlFor={`dsf-${d.dataset_id}`}>Add files (up to {sizeText(info.max_file_bytes)} each)</label>
            <input id={`dsf-${d.dataset_id}`} type="file" multiple disabled={busy} onChange={(e) => { const el = e.target; void add(el.files).then(() => { el.value = ""; }); }} /></div>}
          <p role="status" className="small muted">{state}</p>
          <ActionError error={error} />
          <div className="row"><button type="button" className="btn btn-sm" onClick={() => setEditing(true)}>Change</button>
            <ConfirmButton label="Delete this data" question="Delete it and its files from Agora? Open requests for it cannot run any more." yesLabel="Yes, delete" disabled={busy} onConfirm={async () => { await act(async () => { await traveling.deleteDataset(d.dataset_id); onGone(); }, "Deleted"); }} /></div>
        </>
      )}
    </article>
  );
}
