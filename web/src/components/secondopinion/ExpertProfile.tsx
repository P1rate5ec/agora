"use client";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { secondopinion, type Expert } from "@/lib/api/secondopinion";
import { ApiError } from "@/lib/api/http";
import { useApi } from "@/lib/useApi";
import { ConfirmButton } from "@/components/Confirm";
import { Select, Skeleton, ErrorState, SwitchRow, toast } from "@/components/kit";

const CAPS = [1, 2, 3, 5, 10, 20].map((n) => ({ value: String(n), label: `${n} a week` }));

export function ExpertProfile() {
  const state = useApi(async () => {
    try {
      return { expert: await secondopinion.expert() };
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) return { expert: null };
      throw e;
    }
  }, []);
  if (state.error) return <ErrorState message={state.error} onRetry={state.reload} />;
  if (!state.data) return <Skeleton variant="field" count={3} />;
  const expert = state.data.expert;
  return <Form key={expert ? "in" : "out"} expert={expert} onChange={(e) => state.setData({ expert: e })} />;
}

function Form({ expert, onChange }: { expert: Expert | null; onChange: (e: Expert | null) => void }) {
  const [fields, setFields] = useState(expert?.fields.join(", ") ?? "");
  const [available, setAvailable] = useState(expert?.available ?? true);
  const [confidential, setConfidential] = useState(expert?.accepts_confidential ?? true);
  const [cap, setCap] = useState(String(expert?.weekly_cap ?? 3));
  const [institution, setInstitution] = useState(expert?.institution ?? "");
  const [note, setNote] = useState(expert?.availability_note ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save(e: FormEvent) {
    e.preventDefault();
    const list = fields.split(",").map((f) => f.trim()).filter(Boolean);
    if (!list.length || list.length > 10) { setError("Name between 1 and 10 fields, separated by commas."); return; }
    setBusy(true);
    setError(null);
    try {
      onChange(await secondopinion.saveExpert({ fields: list, available, availability_note: note, institution, accepts_confidential: confidential, weekly_cap: Number(cap) }));
      toast("Saved");
    } catch (x) {
      setError(x instanceof Error ? x.message : "Could not save.");
    } finally {
      setBusy(false);
    }
  }

  const evidence = Object.entries(expert?.evidence.fields ?? {});
  return (
    <div className="stack">
      {expert && (
        <section className="card stack" aria-label="Your verification">
          <h2>{expert.verified ? "Verified by your papers" : "Not verified yet"}</h2>
          {expert.verified ? (
            <ul className="stack so-list">
              {evidence.map(([f, v]) => <li key={f} className="small">{f}: {v.n === 0 ? "no verified paper yet" : `${v.n} verified paper${v.n === 1 ? "" : "s"}`}</li>)}
            </ul>
          ) : (
            <p className="small">You are asked as an expert only once a paper you imported is verified as yours and matches one of your fields. Sign in with ORCID and import your work on <Link href="/profile">your profile</Link>, then save here again.</p>
          )}
          <p className="small muted">
            {expert.taken_this_week} of {expert.weekly_cap} taken this week · {expert.quality.answers} answered
            {expert.quality.acceptance_rate !== null && ` · ${Math.round(expert.quality.acceptance_rate * 100)}% accepted`}
          </p>
        </section>
      )}
      <form className="card stack" onSubmit={save} aria-label="Expert profile" noValidate>
        <h2>{expert ? "Your settings" : "Answer as an expert"}</h2>
        {!expert && <p className="small muted">Opt in to be asked questions in your fields. Answering is free for both sides, and you can pause or leave at any time.</p>}
        <div className="field">
          <label htmlFor="so-fields">Your fields</label>
          <input id="so-fields" type="text" value={fields} onChange={(e) => setFields(e.target.value)} aria-describedby="so-fields-hint" />
          <span id="so-fields-hint" className="hint">Separated by commas, for example: CRISPR screens, protein imaging</span>
        </div>
        <SwitchRow label="Taking questions" hint="Turn off to pause. Your profile is kept." checked={available} onChange={(e) => setAvailable(e.target.checked)} />
        <SwitchRow label="Confidential questions too" hint="You agree to keep each one private before you read it." checked={confidential} onChange={(e) => setConfidential(e.target.checked)} />
        <div className="field">
          <label htmlFor="so-cap">At most</label>
          <Select id="so-cap" value={cap} onChange={setCap} options={CAPS} />
        </div>
        <div className="field">
          <label htmlFor="so-inst">Your institution</label>
          <input id="so-inst" type="text" maxLength={300} value={institution} onChange={(e) => setInstitution(e.target.value)} aria-describedby="so-inst-hint" />
          <span id="so-inst-hint" className="hint">Used to avoid conflicts of interest.</span>
        </div>
        <div className="field">
          <label htmlFor="so-note">Availability note (optional)</label>
          <input id="so-note" type="text" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />
        </div>
        {error && <p role="alert" className="alert alert-error">{error}</p>}
        <div className="row"><button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Saving…" : expert ? "Save" : "Opt in"}</button></div>
      </form>
      {expert && (
        <ConfirmButton label="Stop being an expert" question="Remove your expert profile?" yesLabel="Remove it" onConfirm={async () => {
          try {
            await secondopinion.leaveExperts();
            onChange(null);
          } catch (x) {
            setError(x instanceof Error ? x.message : "Could not remove.");
          }
        }} />
      )}
    </div>
  );
}
