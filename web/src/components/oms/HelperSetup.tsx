"use client";
import { useState, type FormEvent } from "react";
import { overmyshoulder, type HelperProfile, type Window } from "@/lib/api/overmyshoulder";
import { ApiError } from "@/lib/api/http";
import { useApi } from "@/lib/useApi";
import { ConfirmButton } from "@/components/Confirm";
import { ErrorState, Skeleton } from "@/components/kit";
import { Select } from "@/components/kit/Select";
import { SwitchRow } from "@/components/kit/Controls";
import { TimeField } from "@/components/kit/TimeField";
import { message } from "./JoinCall";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const LONG_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const split = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);

function deviceZone(): string {
  return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
}
function zones(current: string): string[] {
  const all = typeof Intl.supportedValuesOf === "function" ? Intl.supportedValuesOf("timeZone") : [];
  return [...new Set([current, deviceZone(), "UTC", ...all])];
}
const clock = (iso: string) => new Date(iso).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });

function OnCall({ profile, onChange }: { profile: HelperProfile; onChange: (p: HelperProfile) => void }) {
  const [err, setErr] = useState<string | null>(null);
  const set = async (minutes: number) => {
    setErr(null);
    try {
      onChange(await overmyshoulder.onCall(minutes));
    } catch (e) {
      setErr(message(e));
    }
  };
  return (
    <div className="stack" role="group" aria-label="On call">
      <p role="status">
        {profile.on_call && profile.on_call_until ? `You are on call until ${clock(profile.on_call_until)}.`
          : "You are not on call. You are still asked during your usual hours."}
      </p>
      <div className="row">
        {[[60, "On call for 1 hour"], [120, "2 hours"], [240, "4 hours"]].map(([m, label]) => (
          <button key={m} type="button" className="btn btn-sm" onClick={() => set(m as number)}>{label}</button>
        ))}
        {profile.on_call && <button type="button" className="btn btn-sm btn-ghost" onClick={() => set(0)}>Go off call</button>}
      </div>
      {err && <p role="alert" className="alert alert-error">{err}</p>}
    </div>
  );
}

function HelperForm({ profile, onSaved }: { profile: HelperProfile | null; onSaved: (p: HelperProfile) => void }) {
  const [skills, setSkills] = useState(profile?.skills_text || (profile?.instruments ?? []).map((t) => t.replaceAll("-", " ")).join(", "));
  const [languages, setLanguages] = useState((profile?.languages ?? ["en"]).join(", "));
  const [timezone, setTimezone] = useState(profile?.timezone ?? deviceZone());
  const [windows, setWindows] = useState<Window[]>(profile?.windows ?? []);
  const [active, setActive] = useState(profile?.active ?? true);
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null);
  const edit = (i: number, patch: Partial<Window>) => setWindows((w) => w.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  async function submit(e: FormEvent) {
    e.preventDefault();
    setStatus(null);
    try {
      onSaved(await overmyshoulder.saveHelper({ skills_text: skills.trim(), languages: split(languages), timezone, windows, active }));
      setStatus({ ok: true, text: "Saved." });
    } catch (x) {
      setStatus({ ok: false, text: message(x) });
    }
  }
  return (
    <form className="stack" onSubmit={submit} aria-label={profile ? "Helper profile" : "Become a helper"}>
      <div className="field">
        <label htmlFor="oms-skills">Instruments and techniques you can help with</label>
        <textarea id="oms-skills" name="skills_text" required value={skills} maxLength={2000} onChange={(e) => setSkills(e.target.value)} />
        <span className="hint">Separate with commas, for example: confocal, Zeiss LSM 880, qPCR</span>
      </div>
      <div className="field">
        <label htmlFor="oms-languages">Languages you can help in</label>
        <input id="oms-languages" name="languages" value={languages} onChange={(e) => setLanguages(e.target.value)} />
        <span className="hint">Short codes, for example: en, fr</span>
      </div>
      <div className="field" style={{ maxWidth: 360 }}>
        <label htmlFor="oms-zone">Time zone</label>
        <Select id="oms-zone" value={timezone} onChange={setTimezone} options={zones(timezone).map((z) => ({ value: z, label: z.replaceAll("_", " ") }))} />
      </div>
      <fieldset className="field">
        <legend>Usual hours when you can be asked</legend>
        {windows.length === 0 && <span className="hint">None yet: you are only asked while you are on call.</span>}
        {windows.map((w, i) => (
          <div key={i} className="stack" role="group" aria-label={`Hours ${i + 1}`} style={{ borderTop: "1px solid var(--border)", paddingTop: 8 }}>
            <div className="row">
              {DAYS.map((d, n) => (
                <label key={d} className="check">
                  <input type="checkbox" aria-label={LONG_DAYS[n]} checked={w.days.includes(n)}
                    onChange={(e) => edit(i, { days: e.target.checked ? [...w.days, n].sort() : w.days.filter((x) => x !== n) })} />
                  <span>{d}</span>
                </label>
              ))}
            </div>
            <div className="row">
              <div style={{ width: 150 }}><TimeField aria-label="From" value={w.start} onChange={(v) => edit(i, { start: v })} /></div>
              <span>to</span>
              <div style={{ width: 150 }}><TimeField aria-label="To" value={w.end} onChange={(v) => edit(i, { end: v })} /></div>
              <button type="button" className="btn btn-sm btn-ghost" onClick={() => setWindows((all) => all.filter((_, j) => j !== i))}>Remove</button>
            </div>
          </div>
        ))}
        <div>
          <button type="button" className="btn btn-sm" disabled={windows.length >= 14}
            onClick={() => setWindows((w) => [...w, { days: [0, 1, 2, 3, 4], start: "09:00", end: "17:00" }])}>Add hours</button>
        </div>
      </fieldset>
      <SwitchRow label="Ask me for help" hint="Turn off to pause without deleting your profile." checked={active} onChange={(e) => setActive(e.target.checked)} />
      <div><button type="submit" className="btn btn-primary">Save helper profile</button></div>
      {status && <p role={status.ok ? "status" : "alert"} className={status.ok ? "small" : "alert alert-error"}>{status.text}</p>}
    </form>
  );
}

export function HelperSetup() {
  const state = useApi(() => overmyshoulder.helper().then((p) => ({ profile: p }), (e) => {
    if (e instanceof ApiError && e.status === 404) return { profile: null };
    throw e;
  }), []);
  const [editing, setEditing] = useState(false);
  if (state.error) return <ErrorState message={state.error} onRetry={state.reload} />;
  if (!state.data) return <Skeleton variant="row" count={2} label="Loading your helper profile" />;
  const { profile } = state.data;
  const set = (p: HelperProfile | null) => state.setData({ profile: p });
  if (!profile && !editing) {
    return (
      <div className="stack" style={{ alignItems: "flex-start" }}>
        <p>Know an instrument well? Say which, and when you can be asked.</p>
        <button type="button" className="btn btn-primary" onClick={() => setEditing(true)}>Become a helper</button>
      </div>
    );
  }
  return (
    <div className="stack">
      {profile && <OnCall profile={profile} onChange={set} />}
      {profile && (
        <p className="small muted">
          Sessions helped: {profile.sessions}{profile.rating !== null ? `. Average rating ${profile.rating} out of 5.` : "."}
        </p>
      )}
      <HelperForm profile={profile} onSaved={set} />
      {profile && (
        <div>
          <ConfirmButton label="Stop being a helper" question="Delete your helper profile?" yesLabel="Delete"
            onConfirm={async () => { await overmyshoulder.removeHelper(); setEditing(false); set(null); }} />
        </div>
      )}
    </div>
  );
}
