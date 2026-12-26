"use client";
import { useEffect, useState, type FormEvent } from "react";
import { ConfirmButton } from "@/components/Confirm";
import { Select } from "@/components/kit/Select";
import { rulebooks, type Params, type Preview, type TemplateKey, type Version } from "./api";
import { KINDS, percent, TEMPLATES } from "./words";
import { message } from "./parts";

interface Draft {
  template: TemplateKey; days: string; exit: "keep_existing" | "existing_only"; notice: string;
  weights: Record<string, string>; lab: string; funder: string; funderPercent: string;
}

function draftFrom(v: Version | null): Draft {
  const p = v?.params ?? {};
  return {
    template: v?.template ?? "equal", days: String(p.objection_days ?? 14), exit: p.exit_rule ?? "keep_existing", notice: p.notice ?? "",
    weights: Object.fromEntries(Object.keys(KINDS).map((k) => [k, String(p.kind_weights?.[k] ?? 1)])),
    lab: p.lab_name ?? "", funder: p.funder_name ?? "", funderPercent: p.funder_bps ? String(p.funder_bps / 100) : "",
  };
}

const whole = (s: string, low: number, high: number) => /^\d+$/.test(s.trim()) && Number(s) >= low && Number(s) <= high;

/** The settings to send, or what is still missing. */
export function toParams(d: Draft): { params: Params } | { problem: string } {
  if (!whole(d.days, 1, 90)) return { problem: "Time to object must be a whole number of days from 1 to 90." };
  const params: Params = { objection_days: Number(d.days), exit_rule: d.exit, notice: d.notice.trim() };
  if (d.template === "lab_owned") {
    if (!d.lab.trim()) return { problem: "Name the lab or institution." };
    params.lab_name = d.lab.trim();
  }
  if (d.template === "funder_first") {
    const bps = Math.round(Number(d.funderPercent) * 100);
    if (!d.funder.trim()) return { problem: "Name the funder or employer." };
    if (!(bps >= 1 && bps <= 10000)) return { problem: "Their share must be between 0.01 and 100 percent." };
    params.funder_name = d.funder.trim();
    params.funder_bps = bps;
  }
  if (d.template === "by_contribution" || d.template === "funder_first") {
    if (!Object.values(d.weights).every((w) => whole(w, 0, 100))) return { problem: "Each kind of work counts a whole number of times from 0 to 100." };
    if (Object.values(d.weights).every((w) => Number(w) === 0)) return { problem: "At least one kind of work must count." };
    params.kind_weights = Object.fromEntries(Object.entries(d.weights).map(([k, w]) => [k, Number(w)]));
  }
  return { params };
}

export function ProposeForm({ groupId, active, projects, onProposed }: { groupId: string; active: Version | null; projects: string[]; onProposed: () => void }) {
  const [d, setD] = useState<Draft>(() => draftFrom(active));
  const [project, setProject] = useState("");
  // The answer is kept with the settings it was computed for, so an old one never shows beside new settings.
  const [answer, setAnswer] = useState<{ key: string; preview?: Preview; error?: string } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const built = toParams(d);
  const key = "params" in built ? JSON.stringify([d.template, built.params, project]) : "";
  const preview = answer?.key === key ? answer.preview : undefined;
  const previewErr = answer?.key === key ? answer.error : undefined;
  const set = (patch: Partial<Draft>) => { setD((x) => ({ ...x, ...patch })); setErr(null); };

  useEffect(() => {
    if (!key) return;
    let live = true;
    const [template, params, subject] = JSON.parse(key) as [TemplateKey, Params, string];
    const t = setTimeout(() => {
      rulebooks.preview(groupId, template, params, subject).then(
        (p) => live && setAnswer({ key, preview: p }), (e) => live && setAnswer({ key, error: message(e) }));
    }, 250);
    return () => { live = false; clearTimeout(t); };
  }, [groupId, key]);

  async function send() {
    if (!("params" in built)) return;
    setErr(null);
    try {
      await rulebooks.propose(groupId, d.template, built.params);
      onProposed();
    } catch (e) { setErr(message(e)); }
  }
  const byWork = d.template === "by_contribution" || d.template === "funder_first";
  return (
    <form className="card stack" aria-labelledby="rb-propose" onSubmit={(e: FormEvent) => e.preventDefault()}>
      <h2 id="rb-propose">{active ? "Propose a change" : "Choose your first rulebook"}</h2>
      <fieldset className="field">
        <legend>How to split</legend>
        {(Object.keys(TEMPLATES) as TemplateKey[]).map((k) => (
          <label key={k} className="check">
            <input type="radio" name="template" checked={d.template === k} onChange={() => set({ template: k })} />
            <span><strong>{TEMPLATES[k].name}</strong><br /><span className="small muted">{TEMPLATES[k].explain}</span></span>
          </label>
        ))}
      </fieldset>
      {d.template === "lab_owned" && (
        <div className="field"><label htmlFor="rb-lab">Lab or institution</label><input id="rb-lab" value={d.lab} maxLength={200} onChange={(e) => set({ lab: e.target.value })} /></div>
      )}
      {d.template === "funder_first" && (
        <>
          <div className="field"><label htmlFor="rb-funder">Funder or employer</label><input id="rb-funder" value={d.funder} maxLength={200} onChange={(e) => set({ funder: e.target.value })} /></div>
          <div className="field"><label htmlFor="rb-pct">Their share (percent)</label><input id="rb-pct" type="number" inputMode="decimal" min={0.01} max={100} step={0.01} value={d.funderPercent} onChange={(e) => set({ funderPercent: e.target.value })} /></div>
        </>
      )}
      {byWork && (
        <fieldset className="field">
          <legend>How much each kind of work counts</legend>
          <p className="hint">1 is normal, 2 counts double, 0 does not count.</p>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(130px, 1fr))", gap: 8 }}>
            {Object.entries(KINDS).map(([k, label]) => (
              <div key={k} className="field"><label htmlFor={`rb-w-${k}`}>{label}</label>
                <input id={`rb-w-${k}`} type="number" inputMode="numeric" min={0} max={100} value={d.weights[k]} onChange={(e) => set({ weights: { ...d.weights, [k]: e.target.value } })} /></div>
            ))}
          </div>
        </fieldset>
      )}
      <div className="field"><label htmlFor="rb-days">Days to object to a new title</label><input id="rb-days" type="number" inputMode="numeric" min={1} max={90} value={d.days} onChange={(e) => set({ days: e.target.value })} /></div>
      <fieldset className="field">
        <legend>When someone leaves the group</legend>
        <label className="check"><input type="radio" name="exit" checked={d.exit === "keep_existing"} onChange={() => set({ exit: "keep_existing" })} />
          <span>They keep what they have, and work they logged still counts</span></label>
        <label className="check"><input type="radio" name="exit" checked={d.exit === "existing_only"} onChange={() => set({ exit: "existing_only" })} />
          <span>They keep what they have and get nothing on new things</span></label>
        <p className="hint">Titles that already exist never change.</p>
      </fieldset>
      <div className="field"><label htmlFor="rb-notice">Note to members (optional)</label><textarea id="rb-notice" rows={3} maxLength={2000} value={d.notice} onChange={(e) => set({ notice: e.target.value })} /></div>
      <div className="stack" aria-live="polite">
        <h3>{active ? "What would change" : "Who would get what"}</h3>
        {byWork && projects.length > 0 && (
          <div className="field"><label htmlFor="rb-pv-project">Try it on a project</label>
            <Select id="rb-pv-project" value={project} onChange={setProject} options={[{ value: "", label: "No project" }, ...projects.map((p) => ({ value: p, label: p }))]} /></div>
        )}
        {"problem" in built ? <p className="small muted">{built.problem}</p>
          : previewErr ? <p role="alert" className="alert alert-error">{previewErr}</p>
          : !preview ? <p className="small muted">Working out shares…</p>
          : <Change preview={preview} />}
      </div>
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      <div>
        <ConfirmButton label="Put it to a vote" danger={false} className="btn-primary" disabled={!("params" in built)} yesLabel="Start the vote"
          question="Start a group vote on this rulebook? Members are told." onConfirm={send} />
      </div>
    </form>
  );
}

function Change({ preview }: { preview: Preview }) {
  const rows = new Map<string, { name: string; now?: number; next?: number }>();
  for (const s of preview.current?.owners ?? []) rows.set(s.user_id ?? s.name, { name: s.name, now: s.share_bps });
  for (const s of preview.proposed?.owners ?? []) rows.set(s.user_id ?? s.name, { ...rows.get(s.user_id ?? s.name), name: s.name, next: s.share_bps });
  if (!rows.size) return <p className="small muted">Nobody in the group can hold a share right now.</p>;
  const p = preview.proposed;
  return (
    <>
      <table style={{ width: "100%" }}>
        <thead><tr><th scope="col" style={{ textAlign: "left" }}>Who</th>{preview.current && <th scope="col" style={{ textAlign: "right" }}>Now</th>}<th scope="col" style={{ textAlign: "right" }}>With this</th></tr></thead>
        <tbody>
          {[...rows].map(([k, r]) => (
            <tr key={k}><th scope="row" style={{ textAlign: "left", fontWeight: 400 }}>{r.name}</th>
              {preview.current && <td style={{ textAlign: "right" }}>{percent(r.now ?? 0)}</td>}<td style={{ textAlign: "right" }}>{percent(r.next ?? 0)}</td></tr>
          ))}
        </tbody>
      </table>
      {p && p.contributors.length > 0 && <p className="small">Named as contributors: {p.contributors.map((c) => c.name).join(", ")}</p>}
      {p?.notes.map((n) => <p key={n} className="small muted">Note: {n}.</p>)}
    </>
  );
}
