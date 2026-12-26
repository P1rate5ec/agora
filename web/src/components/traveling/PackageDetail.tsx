"use client";
import { useState } from "react";
import { traveling, type Package, type TravelingInfo } from "@/lib/api/traveling";
import { useApi } from "@/lib/useApi";
import { ConfirmButton } from "@/components/Confirm";
import { ActionError, Deadline, History, ScrollTable, Steps, Turn, useAction } from "@/components/trustchecks/parts";
import css from "@/components/trustchecks/table.module.css";
import { CodePicker, packCode, type Picked } from "./CodePicker";
import { CodeViewer } from "./CodeViewer";
import { ResultCard } from "./ResultCard";
import { groupName, HISTORY, OVER, typeLabel } from "./words";
import { ReportContent } from "@/components/ReportContent";

type Props = { p: Package; onChange: (p: Package) => void };
const AT = { upload: 0, review: 1, run: 2, release: 3 };

export function PackageDetail({ p, onChange }: Props) {
  const info = useApi(() => traveling.info(), []).data;
  const history = useApi(() => traveling.history(p.package_id), [p.package_id, p.status, p.archive_uploaded, p.results.length]);
  const { busy, error, act } = useAction();
  const sender = p.viewer_role === "requester";
  const released = p.results.filter((r) => r.status === "released");
  return (
    <div className="stack" style={{ gap: 16 }}>
      {p.next_step && <Steps items={sender ? ["Send code", "Their review", "Their run and check"] : ["Code sent", "Review", "Run", "Release"]} at={Math.min(AT[p.next_step], sender ? 2 : 3)} />}
      {p.next_step === "upload" && <Upload p={p} info={info} onChange={onChange} />}
      {p.next_step === "review" && (sender ? <Turn yours={false} title={`Waiting for ${groupName(p)}`}><p>They are reading your code. It runs only if they say yes.</p></Turn> : <Review p={p} info={info} onChange={onChange} />)}
      {p.next_step === "run" && (sender ? <Turn yours={false} title={`${groupName(p)} approved your code`}><p>They run it on their side and look at the table before anything comes back. You hear from us when they decide.</p></Turn> : <Run p={p} onChange={onChange} />)}
      {p.next_step === "release" && <Release p={p} onChange={onChange} />}
      {released.map((r) => (
        <section key={r.result_id} className="card stack"><h2 className="kit-card-title">Result</h2><ResultCard p={p} r={r} />
          <p className="small muted">Checked and released by {groupName(p)}. It shows what the code printed about this data, not that the analysis is right.</p></section>
      ))}
      {OVER[p.status] && <Turn yours={false} title="This request is over"><p>{OVER[p.status]}</p></Turn>}
      {p.review_note && <section className="card stack"><h2 className="kit-card-title">Note from {groupName(p)}</h2><p style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{p.review_note}</p></section>}
      <About p={p} />
      {p.can_act && p.next_step && p.next_step !== "upload" && <CodeViewer p={p} />}
      {p.next_step && (
        <div className="stack">
          <Deadline at={p.expires_at} />
          <ActionError error={error} />
          {p.can_act && <div><ConfirmButton label={sender ? "Take it back" : "Close this request"} question="End it? The code and anything not released are deleted." yesLabel="Yes, end it" disabled={busy}
            onConfirm={async () => { await act(async () => onChange(await traveling.withdraw(p.package_id)), "Ended"); }} /></div>}
        </div>
      )}
      {!!history.data?.length && <details className="card"><summary>History</summary><div style={{ marginTop: 8 }}><History items={history.data} words={HISTORY} /></div></details>}
    </div>
  );
}

function About({ p }: { p: Package }) {
  return (
    <section className="card stack">
      <h2 className="kit-card-title">The request</h2>
      <p>{p.viewer_role === "requester" ? "You asked" : `${p.requester_name} asks`} for a table from <strong>{p.dataset_title ?? "data that is no longer offered"}</strong>.</p>
      {p.description && <p style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{p.description}</p>}
      <div><ReportContent surface="travelinganalysis:package" id={p.package_id} what="this request" /></div>
      <ScrollTable label="Columns that may come back">
        <table className={css.table}>
          <thead><tr><th scope="col">Column</th><th scope="col">Holds</th><th scope="col">Allowed labels</th></tr></thead>
          <tbody>{p.manifest.output_schema.columns.map((c) => (
            <tr key={c.name}><th scope="row">{c.name.replaceAll("_", " ")}</th><td>{typeLabel(c.type)}</td><td>{c.type === "category" ? c.values?.join(", ") ?? "any short text" : ""}</td></tr>
          ))}</tbody>
        </table>
      </ScrollTable>
      <p className="small muted">At most {p.manifest.output_schema.max_rows} rows. Rows with fewer than {p.min_count} records behind them are hidden.</p>
      {p.manifest.allow_free_text && <p className="notice">This table may hold free text. Free text can carry private details, so read the result very carefully before releasing it.</p>}
    </section>
  );
}

function Upload({ p, info, onChange }: Props & { info?: TravelingInfo }) {
  const [files, setFiles] = useState<Picked[]>([]);
  const { busy, error, act } = useAction();
  const send = () => act(async () => {
    const { archive, sha } = await packCode(files, info?.max_files ?? 300, info?.max_file_bytes ?? Infinity);
    if (sha !== p.code_sha256) throw new Error("These are not exactly the files you chose before. Choose the same ones, or take this request back and send a new one.");
    await traveling.uploadArchive(p.package_id, archive);
    onChange(await traveling.get(p.package_id));
  }, "Your code was sent");
  return (
    <Turn yours title="Your code did not arrive">
      <p>The upload was cut off. Choose the same files again. {groupName(p)} hears of your request once the code is here.</p>
      <CodePicker files={files} onChange={setFiles} disabled={busy} />
      <ActionError error={error} />
      <div className="row"><button type="button" className="btn btn-primary" disabled={busy || !files.length} onClick={() => void send()}>{busy ? "Sending…" : "Send the code"}</button></div>
    </Turn>
  );
}

const adminsOnly = (title: string) => <Turn yours={false} title={title}><p>Only an admin of your group can do this step.</p></Turn>;

function Review({ p, info, onChange }: Props & { info?: TravelingInfo }) {
  const floor = info?.min_count_floor ?? 5;
  const [min, setMin] = useState(String(Math.max(p.min_count, floor)));
  const [note, setNote] = useState("");
  const [read, setRead] = useState(false);
  const { busy, error, act } = useAction();
  if (!p.can_act) return adminsOnly("Your admins are reading the code");
  const n = Number(min);
  const okMin = Number.isInteger(n) && n >= floor && n <= 1000;
  return (
    <Turn yours title="Your turn: may this code run next to your data?">
      <p>Read every line below. The code sees all of the data, so your reading it and checking the table afterwards are what protects you. It runs without internet.</p>
      {p.earlier_releases !== undefined && p.earlier_releases > 0 && <p className="notice">{p.requester_name} already got {p.earlier_releases} of at most {p.max_releases} results from this data lately. Several slightly different tables can be compared to find out about single people.</p>}
      <div className="field"><label htmlFor="rv-min">Hide rows with fewer records than</label><input id="rv-min" type="number" min={floor} max={1000} value={min} onChange={(e) => setMin(e.target.value)} aria-invalid={!okMin} />
        {!okMin && <p className="small alert-error-text" role="alert">Use a whole number from {floor} to 1000.</p>}</div>
      <div className="field"><label htmlFor="rv-note">Note to {p.requester_name} (optional)</label><textarea id="rv-note" rows={2} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} /></div>
      <label className="row"><input type="checkbox" checked={read} onChange={(e) => setRead(e.target.checked)} /> <span>I read all of the code below</span></label>
      <ActionError error={error} />
      <div className="row">
        <button type="button" className="btn btn-primary" disabled={busy || !read || !okMin} onClick={() => void act(async () => onChange(await traveling.approve(p.package_id, p.code_sha256, n, note.trim())), "Approved")}>{busy ? "Saving…" : "Approve this code"}</button>
        <ConfirmButton label="Decline" question="Say no and delete the code?" yesLabel="Yes, decline" disabled={busy} onConfirm={async () => { await act(async () => onChange(await traveling.decline(p.package_id, note.trim())), "Declined"); }} />
      </div>
    </Turn>
  );
}

function Run({ p, onChange }: Props) {
  const { busy, error, act } = useAction();
  if (!p.can_act) return adminsOnly("Approved. An admin of your group can run it");
  const last = p.results.at(-1);
  return (
    <Turn yours title={last?.status === "blocked" ? "The last run was blocked. Run it again?" : "Your turn: run the code"}>
      {last?.status === "blocked" && (
        <div className="notice stack"><p>The table was not what was agreed, so nothing of it was kept.</p>
          {(last.violations.length > 0 || last.error) && <ul style={{ margin: 0, paddingLeft: 20 }}>{[...last.violations, ...(last.error ? [last.error] : [])].map((v, i) => <li key={i} style={{ overflowWrap: "anywhere" }}>{v}</li>)}</ul>}
          <p>If it keeps happening, close this request and ask {p.requester_name} to send corrected code.</p></div>
      )}
      <p>It runs with exactly the code you approved. You see the table first; {p.requester_name} is told nothing until you decide.</p>
      <ActionError error={error} />
      <div className="row"><button type="button" className="btn btn-primary" disabled={busy} onClick={() => void act(async () => { await traveling.run(p.package_id); onChange(await traveling.get(p.package_id)); })}>{busy ? "Running, this can take a while…" : "Run it now"}</button></div>
    </Turn>
  );
}

function Release({ p, onChange }: Props) {
  const { busy, error, act } = useAction();
  const r = p.results.findLast((x) => x.status === "pending");
  if (!p.can_act) return adminsOnly("Your admins are checking the result");
  if (!r) return null;
  const decide = (yes: boolean) => act(async () => { await traveling.decide(r.result_id, yes); onChange(await traveling.get(p.package_id)); }, yes ? "Released" : "Not released");
  return (
    <Turn yours title={`Your turn: may ${p.requester_name} have this table?`}>
      <ResultCard p={p} r={r} />
      <p>Check that no row or number points to a single person. Once released it cannot be taken back.</p>
      <ActionError error={error} />
      <div className="row">
        <ConfirmButton className="btn-primary" danger={false} label={busy ? "Saving…" : "Release this table"} question={`Send exactly this table to ${p.requester_name}? It cannot be taken back.`} yesLabel="Yes, release" disabled={busy} onConfirm={async () => { await decide(true); }} />
        <ConfirmButton label="Do not release" question="Delete this table? The request ends." yesLabel="Yes, delete it" disabled={busy} onConfirm={async () => { await decide(false); }} />
      </div>
    </Turn>
  );
}
