"use client";
import { useId, useState, type FormEvent } from "react";
import { AskButton, ConfirmButton } from "@/components/Confirm";
import { Select } from "@/components/kit/Select";
import { Async, EmptyState, StatusTag } from "@/components/ui";
import { useApi } from "@/lib/useApi";
import type { TabProps } from "./CoopView";
import { coops, type DataEntry, type DeleteRequest, type PersonalData } from "./client";
import { FileFingerprintField, Fingerprint, LIST, Part, Problem, isFingerprint, useAction } from "./parts";
import { DATA_WORD, groupName, mySeat, records } from "./words";
import { ReportContent } from "@/components/ReportContent";

const PERSONAL: Record<PersonalData, string> = { no: "No data about people", yes: "Holds data about people", unsure: "Not sure whether it holds data about people" };

export function DataTab({ coop, changed }: TabProps) {
  const state = useApi(() => coops.data(coop.id), [coop.id]);
  const requests = useApi(() => coops.deleteRequests(coop.id), [coop.id]);
  const [adding, setAdding] = useState(false);
  const leaving = new Set(coop.members.filter((m) => m.leaving_at).map((m) => m.group_id));
  const can = coop.my_groups.filter((g) => !leaving.has(g.group_id));
  const one = coop.members.filter((m) => m.status === "active").length < 2;
  const after = () => { state.reload(); changed(); };
  return (
    <div className="stack">
      {(requests.data ?? []).map((r) => <DeleteCard key={r.id} r={r} coop={coop} after={() => { requests.reload(); changed(); }} />)}
      {requests.error && <Problem text={requests.error} />}
      {adding
        ? <AddData coop={coop} groups={can} onDone={(ok) => { setAdding(false); if (ok) after(); }} />
        : (
          <Part title="Data" actions={coop.status === "active" && can.length > 0 && <button type="button" className="btn btn-primary" onClick={() => setAdding(true)}>Add data</button>}>
            <p className="small muted">The files stay with each group. Here you see what each group brings, and a fingerprint that shows whether a file was changed. {one ? "Yours is the only group so far, so its entries count at once." : "An entry counts once another group has checked it."}</p>
            <Async state={state} empty={(d) => !d.length} emptyState={<EmptyState title="No data yet" text="Describe a dataset your group can bring." />}>
              {(rows) => <ul className="stack" style={LIST}>{rows.map((c) => <Entry key={c.id} c={c} coop={coop} after={after} />)}</ul>}
            </Async>
          </Part>
        )}
    </div>
  );
}

function Entry({ c, coop, after }: { c: DataEntry; coop: TabProps["coop"]; after: () => void }) {
  const { busy, error, act } = useAction(after);
  const seat = mySeat(coop);
  const mine = coop.my_groups.some((g) => g.group_id === c.group_id);
  const alone = coop.members.filter((m) => m.status === "active").length < 2;
  const d = c.descriptor;
  const live = c.status === "pending" || c.status === "active";
  return (
    <li className="card stack">
      <div className="spread"><h3 style={{ overflowWrap: "anywhere" }}>{c.name}</h3><StatusTag status={c.status === "active" ? "accepted" : c.status} label={DATA_WORD[c.status]} /></div>
      <p className="small muted">{groupName(coop, c.group_id)} · {records(c.weight)}{d.unit ? ` (${d.unit})` : ""}{d.format ? ` · ${d.format}` : ""}</p>
      {d.description && <p style={{ overflowWrap: "anywhere" }}>{d.description}</p>}
      <p className="small" style={{ overflowWrap: "anywhere" }}><strong>Right to share it:</strong> {d.rights}</p>
      {d.licence && <p className="small"><strong>Its licence:</strong> {d.licence}</p>}
      {d.personal_data && <p className="small">{PERSONAL[d.personal_data]}.{d.personal_data !== "no" ? " Ask your data protection office before it is used." : ""}</p>}
      {c.checked_by_group && <p className="small muted">{c.status === "rejected" ? "Refused" : "Checked"} by {groupName(coop, c.checked_by_group)}.</p>}
      {c.status === "active" && !c.checked_by_group && <p className="small muted">No other group has checked this: there was only one group when it was added.</p>}
      {c.note && <p className="small" style={{ overflowWrap: "anywhere" }}>{c.note}</p>}
      <div><ReportContent surface="coopmodel:contribution" id={c.id} what="this data" mine={coop.my_groups.some((g) => g.group_id === c.group_id)} /></div>
      <Fingerprint value={c.sha256} />
      {c.status === "pending" && mine && <p className="small muted">{alone ? "Counts as soon as a second group has joined and checked it." : "Another group has to check this before it counts."}</p>}
      <Problem text={error} />
      {coop.status === "active" && c.status === "pending" && seat && !mine && (
        <div className="row">
          <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={() => void act(() => coops.checkData(c.id, true))}>Looks right</button>
          <AskButton label="Refuse" prompt="What is wrong with it" submitLabel="Refuse it" required danger onSubmit={async (t) => { await act(() => coops.checkData(c.id, false, t)); }} />
        </div>
      )}
      {coop.status === "active" && live && mine && (
        <div><ConfirmButton label="Withdraw" question="Withdraw this data? New rounds will not use it. A model already trained keeps what it learned." yesLabel="Withdraw it"
          onConfirm={async () => { await act(() => coops.withdrawData(c.id)); }} /></div>
      )}
    </li>
  );
}

function AddData({ coop, groups, onDone }: { coop: TabProps["coop"]; groups: TabProps["coop"]["my_groups"]; onDone: (added: boolean) => void }) {
  const id = useId();
  const [v, setV] = useState({ group: groups[0]!.group_id, name: "", description: "", rights: "", unit: "", format: "", licence: "", count: "", personal: "" });
  const [sha, setSha] = useState("");
  const { busy, error, setError, act } = useAction();
  const set = (k: keyof typeof v) => (x: string) => setV((o) => ({ ...o, [k]: x }));
  const text = (k: "name" | "unit" | "format" | "licence", label: string, max: number, hint?: string) => (
    <div className="field"><label htmlFor={`${id}-${k}`}>{label}</label>
      <input id={`${id}-${k}`} type="text" maxLength={max} value={v[k]} onChange={(e) => set(k)(e.target.value)} aria-describedby={hint ? `${id}-${k}-h` : undefined} />
      {hint && <span className="hint" id={`${id}-${k}-h`}>{hint}</span>}</div>
  );
  async function submit(e: FormEvent) {
    e.preventDefault();
    const n = /^\d{1,10}$/.test(v.count.trim()) ? Number(v.count) : 0;
    if (!v.name.trim()) return setError("Give the dataset a name.");
    if (n < 1 || n > 1_000_000_000) return setError("The number of records must be a whole number from 1 to 1,000,000,000.");
    if (!v.rights.trim()) return setError("Say why your group may share this data.");
    if (!v.personal) return setError("Say whether it holds data about people.");
    if (!isFingerprint(sha)) return setError("Choose the file, or give its 64-character fingerprint.");
    const extra = Object.fromEntries((["description", "unit", "format", "licence"] as const).filter((k) => v[k].trim()).map((k) => [k, v[k].trim()]));
    const ok = await act(() => coops.addData(coop.id, {
      group_id: v.group, name: v.name.trim(), sha256: sha, weight: n, descriptor: { rights: v.rights.trim(), personal_data: v.personal as PersonalData, ...extra },
    }));
    if (ok) onDone(true);
  }
  return (
    <Part title="Add data">
      <form className="stack" onSubmit={(e) => void submit(e)} aria-label="Add data" noValidate>
        {groups.length > 1 && <div className="field"><label htmlFor={`${id}-g`}>Your group</label>
          <Select id={`${id}-g`} value={v.group} onChange={set("group")} options={groups.map((g) => ({ value: g.group_id, label: g.group_name }))} /></div>}
        {text("name", "Name of the dataset", 200)}
        <div className="field"><label htmlFor={`${id}-d`}>What is in it</label><textarea id={`${id}-d`} rows={3} maxLength={500} value={v.description} onChange={(e) => set("description")(e.target.value)} /></div>
        <div className="field"><label htmlFor={`${id}-c`}>Number of records</label>
          <input id={`${id}-c`} type="text" inputMode="numeric" value={v.count} onChange={(e) => set("count")(e.target.value)} aria-describedby={`${id}-ch`} />
          <span className="hint" id={`${id}-ch`}>Shares{coop.rulebook.voting_weights === "contribution" ? " and votes" : ""} can depend on this, so another group checks it. Count the same way as the other groups.</span></div>
        {text("unit", "What one record is (optional)", 100, "For example: image, cell, water sample.")}
        {text("format", "File format (optional)", 100)}
        <div className="field"><label htmlFor={`${id}-r`}>Why your group may share it</label>
          <textarea id={`${id}-r`} rows={2} maxLength={500} value={v.rights} onChange={(e) => set("rights")(e.target.value)} aria-describedby={`${id}-rh`} />
          <span className="hint" id={`${id}-rh`}>For example: we collected it ourselves, or the licence of the source allows it.</span></div>
        {text("licence", "Licence of the data (optional)", 100)}
        <div className="field"><label htmlFor={`${id}-pd`}>Is it about people</label>
          <Select id={`${id}-pd`} value={v.personal} onChange={set("personal")} options={[{ value: "no", label: "No" }, { value: "yes", label: "Yes" }, { value: "unsure", label: "Not sure" }]} />
          {v.personal && v.personal !== "no" && <span className="hint">Ask your data protection office first. Consent forms often do not cover training a model with other groups.</span>}</div>
        <FileFingerprintField label="The data file" value={sha} onChange={setSha} />
        <Problem text={error} />
        <div className="row">
          <button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Adding…" : "Add it"}</button>
          <button type="button" className="btn btn-ghost" onClick={() => onDone(false)}>Cancel</button>
        </div>
      </form>
    </Part>
  );
}

function DeleteCard({ r, coop, after }: { r: DeleteRequest; coop: TabProps["coop"]; after: () => void }) {
  const { error, act } = useAction(after);
  const seat = mySeat(coop);
  const mine = seat && r.waiting.includes(seat.group_id);
  if (!r.waiting.length) return null;
  return (
    <Part title={`Delete the data of ${r.group_name}`}>
      <p>{r.group_name} left and asks every group to delete its copies of this data. Agora cannot see your files, so each group says for itself that it is done.</p>
      <ul>{r.items.map((i) => <li key={i.sha256}>{i.name}<Fingerprint value={i.sha256} /></li>)}</ul>
      <p className="small muted">Still to answer: {r.waiting.map((g) => groupName(coop, g)).join(", ")}.</p>
      <Problem text={error} />
      {mine && <div><ConfirmButton label="We deleted our copies" danger={false} question={`Confirm that ${seat.group_name} has no copy left, backups included?`} yesLabel="Yes, all deleted"
        onConfirm={async () => { await act(() => coops.confirmDeleted(r.id)); }} /></div>}
    </Part>
  );
}
