"use client";
import { useMemo, useState, type FormEvent } from "react";
import { areaName, raceradar, SUBJECT_AREAS, type RadarConfig } from "@/lib/api/raceradar";
import { useApi } from "@/lib/useApi";
import { features, fingerprint } from "@/lib/raceradar/fingerprint";
import { formatDay } from "@/lib/format";
import { SwitchRow, toast } from "@/components/kit";
import { ConfirmButton } from "@/components/Confirm";
import { CardHead } from "@/components/discovery/parts";
import { Async, EmptyState, StatusTag, Tags } from "@/components/ui";

export function Drafts({ groupId, admin, config }: { groupId: string; admin: boolean; config: RadarConfig }) {
  const state = useApi(() => raceradar.drafts(groupId), [groupId]);

  async function remove(id: string) {
    try {
      await raceradar.remove(id);
      toast("Draft deleted, with its alerts.");
    } catch (err) {
      toast({ message: (err as Error).message, tone: "error" });
    }
    state.reload();
  }

  return (
    <>
      <Async state={state} empty={(l) => l.length === 0} emptyState={
        <EmptyState k="write" title="No drafts yet" text="Add what you are working on to be told when something close appears." />}>
        {(list) => (
          <ul className="mp-list" aria-label="Watched drafts">
            {list.map((d) => (
              <li key={d.id} className="card mp-card">
                <CardHead title={d.label || "Draft without a name"} status={d.needs_adding_again
                  ? <StatusTag status="expired" label="Not watched" /> : <StatusTag status="active" label="Watching" />} />
                {d.needs_adding_again && <p className="alert alert-warning small">Agora changed how it protects drafts, so this one can no longer be compared. {admin ? "Delete it and add it again below." : "Ask a group admin to add it again."}</p>}
                <p className="mp-meta">Added {formatDay(d.created_at)} · {d.keyword_count} different words{d.blind ? " · also matched with other groups" : ""}</p>
                {d.categories.length > 0 && <Tags items={d.categories.map(areaName)} label="Subject areas" />}
                {admin && (
                  <div className="mp-acts">
                    <ConfirmButton label="Delete" question="Delete this draft and its alerts?" yesLabel="Delete it" onConfirm={() => remove(d.id)} />
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </Async>
      {admin ? <AddDraft groupId={groupId} config={config} onAdded={state.reload} />
        : <p className="notice">Only group admins add or delete drafts.</p>}
    </>
  );
}

function AddDraft({ groupId, config, onAdded }: { groupId: string; config: RadarConfig; onAdded: () => void }) {
  const [label, setLabel] = useState("");
  const [title, setTitle] = useState("");
  const [abstract, setAbstract] = useState("");
  const [keywords, setKeywords] = useState("");
  const [areas, setAreas] = useState<string[]>([]);
  const [blind, setBlind] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const parts = useMemo(() => [title, abstract, ...keywords.split(/[,;\n]/)], [title, abstract, keywords]);
  const found = useMemo(() => features(parts), [parts]);
  const need = blind ? config.min_matched_words : config.min_words;
  const tooLong = found.words.length > config.max_words || found.pairs.length > config.max_pairs;
  const ready = found.words.length >= need && !tooLong && (areas.length > 0 || blind);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!ready) return;
    setBusy(true);
    setError("");
    try {
      await raceradar.add(groupId, { ...(await fingerprint(parts)), categories: areas, label: label.trim(), blind });
      setLabel(""); setTitle(""); setAbstract(""); setKeywords(""); setAreas([]); setBlind(false);
      toast("Draft added. Your text stayed on this device.");
      onAdded();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="card stack" onSubmit={submit} aria-labelledby="rr-add">
      <h2 id="rr-add">Add a draft</h2>
      <div className="field"><label htmlFor="rr-label">Your name for it</label>
        <input id="rr-label" maxLength={80} value={label} onChange={(e) => setLabel(e.target.value)} aria-describedby="rr-label-h" />
        <span id="rr-label-h" className="hint">Only your group sees it.</span></div>
      <div className="field"><label htmlFor="rr-title">Title</label>
        <input id="rr-title" maxLength={500} value={title} onChange={(e) => setTitle(e.target.value)} /></div>
      <div className="field"><label htmlFor="rr-abstract">Abstract or description</label>
        <textarea id="rr-abstract" rows={6} maxLength={8000} value={abstract} onChange={(e) => setAbstract(e.target.value)} /></div>
      <div className="field"><label htmlFor="rr-keywords">Keywords</label>
        <input id="rr-keywords" placeholder="Separate them with commas" maxLength={1000} value={keywords} onChange={(e) => setKeywords(e.target.value)} /></div>
      <fieldset className="field">
        <legend>Watch new preprints in (up to 5)</legend>
        <div className="choice-grid">
          {SUBJECT_AREAS.map(([code, name]) => (
            <label key={code} className="check">
              <input type="checkbox" checked={areas.includes(code)} disabled={!areas.includes(code) && areas.length >= 5}
                onChange={(e) => setAreas(e.target.checked ? [...areas, code] : areas.filter((a) => a !== code))} />
              {name}
            </label>
          ))}
        </div>
      </fieldset>
      <SwitchRow label="Also look for other groups" checked={blind} onChange={(e) => setBlind(e.target.checked)}
        hint={`If another group’s private work is close, both are told there is a match, never who. Names appear only if both agree. Checked from ${config.match_after_days} days after you add it.`} />
      <p className="small muted" aria-live="polite">
        {found.words.length} different words so far (at least {need}{tooLong ? `, at most ${config.max_words}: shorten it` : ""}).
        Only scrambled codes of these words leave your device. Your text is not sent.
      </p>
      {error && <p className="alert alert-error" role="alert">{error}</p>}
      <div className="row"><button type="submit" className="btn btn-primary" disabled={!ready || busy}>{busy ? "Adding…" : "Add draft"}</button></div>
    </form>
  );
}
