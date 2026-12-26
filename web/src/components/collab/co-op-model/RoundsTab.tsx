"use client";
import Link from "next/link";
import { useId, useState, type FormEvent } from "react";
import { AskButton } from "@/components/Confirm";
import { Select } from "@/components/kit/Select";
import { Async, EmptyState, StatusTag } from "@/components/ui";
import { formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import type { TabProps } from "./CoopView";
import { coops, type LabJob, type Place, type PlaceKind, type Round } from "./client";
import { FileFingerprintField, Fingerprint, LIST, Part, Problem, isFingerprint, useAction } from "./parts";
import { PLACES, ROUND_WORD, changeText, groupName, mySeat, records, sentence } from "./words";
import { ReportContent } from "@/components/ReportContent";

export function RoundsTab({ coop, changed, go }: TabProps) {
  const state = useApi(() => coops.rounds(coop.id), [coop.id]);
  const after = () => { state.reload(); changed(); };
  const open = state.data?.some((r) => r.status === "planned" || r.status === "reported");
  return (
    <div className="stack">
      <p className="small muted">Agora does not train anything itself. It keeps the agreement: the groups vote on a round, a group trains in the place they chose, and the result is recorded here with proof.</p>
      <Async state={state} empty={(d) => !d.length} emptyState={<EmptyState title="No training round yet" text="A round starts with a vote. It uses the checked data of all groups." />}>
        {(rows) => <ul className="stack" style={LIST}>{[...rows].reverse().map((r) => <RoundCard key={r.id} r={r} coop={coop} after={after} />)}</ul>}
      </Async>
      {state.data && !open && coop.status === "active" && mySeat(coop) && <StartRound coop={coop} onAsked={() => { changed(); go("votes"); }} />}
    </div>
  );
}

interface Offer { places: Place[]; jobs: LabJob[] }
/** A lab can only be used through an agreement, so its place counts as ready once this group has one to choose. */
async function loadPlaces(coopId: string, groupId: string): Promise<Offer> {
  const rows = await coops.places(coopId);
  const lab = rows.find((p) => p.kind === "ftlab");
  if (!lab || !(lab.ready || /choose one/.test(lab.reason))) return { places: rows, jobs: [] };
  const jobs = (await coops.labJobs()).filter((j) => j.group_id === groupId && (j.status === "agreed" || j.status === "training"));
  const now: Place = jobs.length ? { ...lab, ready: true, reason: "" } : { ...lab, ready: false, reason: "your group has no running agreement with a lab" };
  return { places: rows.map((p) => (p.kind === "ftlab" ? now : p)), jobs };
}
const why = (reason: string) => sentence(reason.replace(/^No training location is set up: /, ""));

function StartRound({ coop, onAsked }: { coop: TabProps["coop"]; onAsked: () => void }) {
  const id = useId();
  const seat = mySeat(coop)!;
  const [picked, setPicked] = useState<PlaceKind | null>(null);
  const [job, setJob] = useState("");
  const { busy, error, setError, act } = useAction();
  const places = useApi(() => loadPlaces(coop.id, seat.group_id), [coop.id, seat.group_id]);
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!picked) return setError("Choose where to train.");
    if (picked === "ftlab" && !job) return setError("Choose the lab agreement.");
    if (await act(() => coops.propose(coop.id, "start_round", { location: picked === "ftlab" ? { kind: picked, ref: job } : { kind: picked } }))) onAsked();
  }
  return (
    <Part title="Ask for a training round">
      <Async state={places}>
        {({ places: rows, jobs }) => (
          <form className="stack" onSubmit={(e) => void submit(e)} aria-label="Ask for a training round" noValidate>
            {!rows.some((p) => p.ready) && <p role="status" className="alert">No training location is set up, so no round can start. Each place below says what is missing.</p>}
            <fieldset className="stack" style={{ border: 0, padding: 0, margin: 0 }}>
              <legend className="small muted">Where to train</legend>
              {rows.map((p) => (
                <div key={p.kind}>
                  <label className="check"><input type="radio" name={`${id}-place`} value={p.kind} checked={picked === p.kind} disabled={!p.ready}
                    onChange={() => { setPicked(p.kind); setError(null); }} aria-describedby={`${id}-${p.kind}`} /> <strong>{PLACES[p.kind].label}</strong></label>
                  <p className="small muted" id={`${id}-${p.kind}`}>{PLACES[p.kind].help} {!p.ready && p.reason ? why(p.reason) : ""}{p.simulated ? " Test mode: this place is a stand-in on this server and trains nothing." : ""}</p>
                </div>
              ))}
            </fieldset>
            {picked === "ftlab" && (
              <div className="field"><label htmlFor={`${id}-job`}>Lab agreement</label>
                <Select id={`${id}-job`} value={job} onChange={setJob} options={jobs.map((j) => ({ value: j.id, label: [j.goal || "Agreement", j.base_model].filter(Boolean).join(", ") }))} /></div>
            )}
            <Problem text={error} />
            <div><button type="submit" className="btn btn-primary" disabled={busy || !rows.some((p) => p.ready)}>{busy ? "Asking…" : "Put it to a vote"}</button></div>
          </form>
        )}
      </Async>
    </Part>
  );
}

function RoundCard({ r, coop, after }: { r: Round; coop: TabProps["coop"]; after: () => void }) {
  const { busy, error, act } = useAction(after);
  const [form, setForm] = useState<"record" | "check" | null>(null);
  const seat = mySeat(coop);
  const mine = coop.my_groups.some((g) => g.group_id in r.weights);
  const running = coop.status === "active" && (r.status === "planned" || r.status === "reported");
  const mayRecord = running && r.status === "planned" && !!seat && seat.group_id in r.weights;
  const mayCheck = running && coop.todo.some((t) => t.kind === "check_model" && t.id === r.id);
  const proposerHere = coop.members.some((m) => m.group_id === r.opened_by_group && m.status === "active");
  const mayCancel = running && !!seat && (seat.group_id === r.opened_by_group || !proposerHere);
  const others = Object.keys(r.weights).filter((g) => g !== r.reported_group_id).map((g) => groupName(coop, g));
  return (
    <li><Part title={`Round ${r.number}`} actions={<StatusTag status={r.status} label={ROUND_WORD[r.status]} />}>
      <dl className="kv">
        <div><dt>Where</dt><dd>{PLACES[r.location.kind].label}{r.location.host_group_id && r.location.kind === "workspace" ? ` (${groupName(coop, r.location.host_group_id)})` : ""}</dd></div>
        <div><dt>Asked by</dt><dd>{groupName(coop, r.opened_by_group)}, {formatDay(r.created_at)}</dd></div>
        <div><dt>Data used</dt><dd>{Object.entries(r.weights).map(([g, n]) => `${groupName(coop, g)}: ${records(n)}`).join("; ") || "None"}</dd></div>
      </dl>
      {r.location.simulated && <p className="notice" role="note">Test mode: this place is a stand-in and trains nothing.</p>}
      {r.location.kind === "neutral_ground" && r.job_ref && mine && (
        <p className="small"><Link href={`/neutral-ground?room=${encodeURIComponent(r.job_ref)}`}>Open the room of this round</Link>{r.status === "planned" ? ". An admin of the other group accepts it there first; then both groups bring their files and approve the training program." : ""}</p>
      )}
      {r.status === "planned" && <p className="small">{r.location.kind === "neutral_ground"
        ? "Next: when both groups have signed the trained model in the room, download it and record it here."
        : "Next: a group with data in this round trains the model and records the result."}</p>}
      {r.status === "reported" && <p className="small">{groupName(coop, r.reported_group_id)} recorded a result. Next: {others.length ? others.join(" or ") : "another group"} checks that it holds the same file.</p>}
      {r.note && <p className="small" style={{ overflowWrap: "anywhere" }}><strong>How it was trained:</strong> {r.note}</p>}
      {r.note && <div><ReportContent surface="coopmodel:round" id={r.id} what="this note" /></div>}
      {r.reported_sha256 && <Fingerprint value={r.reported_sha256} label="Fingerprint of the model" />}
      {r.changes.length > 0 && <ul className="small muted">{r.changes.map((x, i) => <li key={i} style={{ overflowWrap: "anywhere" }}>{changeText(coop, x)}</li>)}</ul>}
      <Problem text={error} />
      {form === "record" && <Record r={r} onClose={(done) => { setForm(null); if (done) after(); }} />}
      {form === "check" && <Check r={r} onClose={(done) => { setForm(null); if (done) after(); }} />}
      {!form && (
        <div className="row">
          {mayRecord && <button type="button" className="btn btn-primary btn-sm" onClick={() => setForm("record")}>Record the result</button>}
          {mayCheck && <button type="button" className="btn btn-primary btn-sm" onClick={() => setForm("check")}>Check the result</button>}
          {running && r.status === "reported" && seat && <AskButton label="Send back" prompt="What is wrong with the result" submitLabel="Send it back" required
            onSubmit={async (t) => { await act(() => coops.sendBack(r.id, t)); }} />}
          {mayCancel && !busy && <AskButton label="Cancel the round" prompt="Why it is cancelled" submitLabel="Cancel the round" required danger
            onSubmit={async (t) => { await act(() => coops.cancelRound(r.id, t)); }} />}
        </div>
      )}
    </Part></li>
  );
}

function Record({ r, onClose }: { r: Round; onClose: (done: boolean) => void }) {
  const id = useId();
  const [sha, setSha] = useState("");
  const [note, setNote] = useState("");
  const { busy, error, setError, act } = useAction();
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!isFingerprint(sha)) return setError("Choose the trained model file, or give its 64-character fingerprint.");
    if (r.location.kind === "workspace" && !note.trim()) return setError("Say how and where the model was trained, so another group can check it.");
    if (await act(() => coops.recordResult(r.id, sha, note.trim()))) onClose(true);
  }
  return (
    <form className="stack" onSubmit={(e) => void submit(e)} aria-label={`Record the result of round ${r.number}`} noValidate>
      <p className="small">Record this only when the training is finished. Give the other groups the same file yourselves; Agora does not pass it on.</p>
      <FileFingerprintField label="The trained model file" value={sha} onChange={setSha} />
      <div className="field"><label htmlFor={`${id}-n`}>How and where it was trained</label>
        <textarea id={`${id}-n`} rows={3} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} /></div>
      <Problem text={error} />
      <div className="row"><button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Recording…" : "Record it"}</button>
        <button type="button" className="btn btn-ghost" onClick={() => onClose(false)}>Close</button></div>
    </form>
  );
}

function Check({ r, onClose }: { r: Round; onClose: (done: boolean) => void }) {
  const [sha, setSha] = useState("");
  const { busy, error, setError, act } = useAction();
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!isFingerprint(sha)) return setError("Choose your copy of the model file, or give its 64-character fingerprint.");
    if (sha !== r.reported_sha256) return setError("Your file is not the one that was recorded. Ask for the right file, or send the result back.");
    if (await act(() => coops.confirmResult(r.id, sha))) onClose(true);
  }
  return (
    <form className="stack" onSubmit={(e) => void submit(e)} aria-label={`Check the result of round ${r.number}`} noValidate>
      <p className="small">Choose the copy of the model you received, not a new one. If its fingerprint is the same, the model version is created and the shares are fixed.</p>
      <FileFingerprintField label="Your copy of the model file" value={sha} onChange={setSha} />
      <Problem text={error} />
      <div className="row"><button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Checking…" : "Confirm it is the same file"}</button>
        <button type="button" className="btn btn-ghost" onClick={() => onClose(false)}>Close</button></div>
    </form>
  );
}
