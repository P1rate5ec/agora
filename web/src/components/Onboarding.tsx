"use client";
import { useEffect, useState } from "react";
import { FeedLinkCard } from "./FeedLink";
import { profile, ONBOARDING_STEPS, type OnboardingStep, type ProfileField, type ProfileIn } from "@/lib/api/profile";
import { integrations, type ImportConsent } from "@/lib/api/integrations";
import { account } from "@/lib/api/account";

const ORCID_RE = /^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$/;
import type { Visibility } from "@/lib/api/types";
import { ListInput } from "./ListInput";
import { VisibilitySelect } from "./VisibilitySelect";
import { BlindSpotCard } from "./Wave2Cards";

const TITLES: Record<OnboardingStep, string> = {
  basics: "About you",
  fields: "Your fields", methods: "Methods and skills", topics: "Topics you work on", career_stage: "Career stage",
  goals: "What are you looking for?", open_questions: "Open questions", availability: "Availability",
  visibility: "Who sees what", import: "Import your papers",
};
const CAREER = ["undergrad", "masters", "phd", "postdoc", "faculty", "industry", "independent", "other"];
const GOALS = ["collaborator", "co-author", "mentor", "mentee", "study group"];
const VIS_FIELDS: { key: ProfileField; label: string }[] = [
  { key: "bio", label: "Bio" }, { key: "fields", label: "Fields" }, { key: "methods", label: "Methods" },
  { key: "topics", label: "Topics" }, { key: "career_stage", label: "Career stage" }, { key: "goals", label: "Goals" },
  { key: "open_questions", label: "Open questions" }, { key: "availability", label: "Availability" },
];

export function Onboarding({ onDone }: { onDone: () => void }) {
  const [i, setI] = useState(0);
  const step = ONBOARDING_STEPS[i]!;
  const [data, setData] = useState<Required<Pick<ProfileIn, "fields" | "methods" | "topics" | "goals" | "open_questions">> & ProfileIn>({
    display_name: "", bio: "",
    fields: [], methods: [], topics: [], goals: [], open_questions: [], career_stage: null, availability: "",
    visibility: Object.fromEntries(VIS_FIELDS.map((f) => [f.key, f.key === "open_questions" || f.key === "availability" ? "matches" : "public"])),
  });
  const [consent, setConsent] = useState<ImportConsent>({ orcid: false, openalex: false, orcid_id: "" });
  const [hasOrcid, setHasOrcid] = useState(false);  // signed in with ORCID: the iD is already on the account
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (patch: ProfileIn) => setData((d) => ({ ...d, ...patch }));
  useEffect(() => {  // start from the name the member already has (sign-in name or an earlier attempt)
    let live = true;
    profile.me().then((p) => {
      if (live && p.display_name) setData((d) => (d.display_name ? d : { ...d, display_name: p.display_name, bio: d.bio || p.bio || "" }));
    }).catch(() => undefined);
    account.me().then((a) => { if (live) setHasOrcid(Boolean(a.orcid)); }).catch(() => undefined);
    return () => { live = false; };
  }, []);

  function payload(): ProfileIn {
    if (step === "visibility") return { visibility: data.visibility };
    if (step === "basics") return { ...(data.display_name?.trim() ? { display_name: data.display_name.trim() } : {}), bio: data.bio };
    if (step === "import") return {};
    return { [step]: data[step as keyof ProfileIn] } as ProfileIn;
  }

  async function next(skip = false) {
    setBusy(true);
    setError(null);
    try {
      if (step === "import" && !skip) {
        const id = consent.orcid_id?.trim() ?? "";
        if ((consent.orcid || consent.openalex) && !hasOrcid && !ORCID_RE.test(id)) {
          setError("Enter your ORCID iD (like 0000-0002-1825-0097) to import your papers, or untick the import.");
          return;
        }
        await integrations.setConsent({ ...consent, orcid_id: id || undefined });
        if (consent.orcid || consent.openalex) await integrations.runImport(consent);
      }
      await profile.onboardingStep(step, skip ? {} : payload(), skip);
      if (i === ONBOARDING_STEPS.length - 1) {
        await profile.finishOnboarding();
        onDone();
      }
      else setI(i + 1);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="card narrow stack" onSubmit={(e) => { e.preventDefault(); void next(); }} aria-labelledby="ob-title">
      <div className="progress" role="progressbar" aria-valuemin={1} aria-valuemax={ONBOARDING_STEPS.length} aria-valuenow={i + 1}
        aria-label={`Step ${i + 1} of ${ONBOARDING_STEPS.length}`}>
        <div style={{ width: `${((i + 1) / ONBOARDING_STEPS.length) * 100}%` }} />
      </div>
      <p className="small muted">Step {i + 1} of {ONBOARDING_STEPS.length}</p>
      <h1 id="ob-title">{TITLES[step]}</h1>
      {i === ONBOARDING_STEPS.length - 1 && <BlindSpotCard />}

      {step === "basics" && (
        <>
          <div className="field">
            <label htmlFor="ob-name">Display name</label>
            <input id="ob-name" type="text" maxLength={200} value={data.display_name ?? ""} onChange={(e) => set({ display_name: e.target.value })} />
          </div>
          <div className="field">
            <label htmlFor="ob-bio">Short bio</label>
            <textarea id="ob-bio" maxLength={3000} value={data.bio ?? ""} onChange={(e) => set({ bio: e.target.value })} />
          </div>
        </>
      )}
      {step === "fields" && <ListInput id="fields" label="Fields" hint="e.g. Ecology, Applied mathematics" value={data.fields} onChange={(v) => set({ fields: v })} />}
      {step === "methods" && <ListInput id="methods" label="Methods" hint="e.g. Bayesian inference, scRNA-seq, Python" value={data.methods} onChange={(v) => set({ methods: v })} />}
      {step === "topics" && <ListInput id="topics" label="Topics" value={data.topics} onChange={(v) => set({ topics: v })} />}
      {step === "career_stage" && (
        <div className="field">
          <label htmlFor="career">Career stage</label>
          <select id="career" value={data.career_stage ?? ""} onChange={(e) => set({ career_stage: e.target.value || null })}>
            <option value="">Choose…</option>
            {CAREER.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
        </div>
      )}
      {step === "goals" && (
        <fieldset className="stack">
          <legend>I am looking for</legend>
          {GOALS.map((g) => (
            <label key={g} className="check">
              <input type="checkbox" checked={data.goals.includes(g)}
                onChange={(e) => set({ goals: e.target.checked ? [...data.goals, g] : data.goals.filter((x) => x !== g) })} />
              <span>{g}</span>
            </label>
          ))}
        </fieldset>
      )}
      {step === "open_questions" && <ListInput id="questions" label="Questions you are stuck on" max={10} hint="Up to 10. Visible to matches by default." value={data.open_questions} onChange={(v) => set({ open_questions: v })} />}
      {step === "availability" && (
        <div className="field">
          <label htmlFor="availability">When can you collaborate?</label>
          <textarea id="availability" maxLength={500} value={data.availability ?? ""} onChange={(e) => set({ availability: e.target.value })} />
        </div>
      )}
      {step === "visibility" && (
        <div className="stack">
          <p className="muted">Choose who sees each field. You can change this any time in Settings.</p>
          {VIS_FIELDS.map((f) => (
            <VisibilitySelect key={f.key} id={`vis-${f.key}`} label={f.label}
              value={(data.visibility?.[f.key] ?? "public") as Visibility}
              onChange={(v) => set({ visibility: { ...data.visibility, [f.key]: v } })} />
          ))}
        </div>
      )}
      {step === "import" && (
        <fieldset className="stack">
          <legend>Import consent</legend>
          <p className="small muted">Nothing is imported without your consent. We store titles, abstracts, DOIs and topics to improve matching.</p>
          <label className="check"><input type="checkbox" checked={consent.orcid} onChange={(e) => setConsent({ ...consent, orcid: e.target.checked })} />
            <span>Import my works from ORCID</span></label>
          <label className="check"><input type="checkbox" checked={consent.openalex} onChange={(e) => setConsent({ ...consent, openalex: e.target.checked })} />
            <span>Look up my papers and topics in OpenAlex</span></label>
          {(consent.orcid || consent.openalex) && (
            <div className="field">
              <label htmlFor="ob-orcid">Your ORCID iD{hasOrcid ? " (optional: you signed in with ORCID)" : ""}</label>
              <input id="ob-orcid" inputMode="text" autoComplete="off" placeholder="0000-0000-0000-0000"
                value={consent.orcid_id ?? ""} onChange={(e) => setConsent({ ...consent, orcid_id: e.target.value })} />
              <p className="small muted">Both imports look up your works by this iD.</p>
            </div>
          )}
        </fieldset>
      )}

      {step === "import" && <FeedLinkCard />}

      {error && <p role="alert" className="alert alert-error">{error}</p>}
      <div className="spread">
        <button type="button" className="btn btn-ghost" disabled={i === 0 || busy} onClick={() => setI(i - 1)}>Back</button>
        <div className="row">
          <button type="button" className="btn" disabled={busy} onClick={() => void next(true)}>Skip</button>
          <button type="submit" className="btn btn-primary" disabled={busy}>{i === ONBOARDING_STEPS.length - 1 ? "Finish" : "Next"}</button>
        </div>
      </div>
    </form>
  );
}
