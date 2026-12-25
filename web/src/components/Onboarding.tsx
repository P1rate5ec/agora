"use client";
/** Short onboarding (Kimi V1 plan phase 2 item 9; ui-redesign §8): three parts instead of ten steps. Each part is
 * saved on the server when the member moves on, so a reload, closing the tab or signing out and back in resumes at
 * the first part not saved yet. "I'll finish this later" keeps what is saved and lets the member into the app. The
 * last part previews what other people see and offers an optional, verified-only works import. */
import { CAREER_STAGES } from "@/lib/careerStages";
import { Select } from "@/components/kit/Select";
import { useEffect, useState, type ReactNode } from "react";
import { FeedLinkCard } from "./FeedLink";
import { CHAPTERS, profile, type Chapter, type Profile, type ProfileField, type ProfileIn } from "@/lib/api/profile";
import type { Visibility } from "@/lib/api/types";
import { VisibilitySelect } from "./VisibilitySelect";
import { VerifiedImportCard, VisibilityPreview } from "./OnboardingParts";
import { UnverifiedImportCard } from "./UnverifiedImport";
import { ChipsInput } from "./profile/ChipsInput";
import { AutoTextarea } from "./profile/AutoTextarea";
import { ErrorState, SkeletonGroup, SkeletonShape } from "./kit";
import { loadDraft, saveDraft } from "@/lib/drafts";
import { useFeedLinkResult } from "@/lib/feed/linkReturn";
import { invalidate } from "@/lib/queryCache";
import { matching } from "@/lib/api/matching";
import { useQuery } from "@/lib/useApi";
import { MatchAnswersFields, answersPayload, useAnswersDraft } from "./MatchAnswersFields";
import { OverlapCard } from "./privacy/OverlapCard";
import { RecognitionCard } from "./privacy/RecognitionCard";
import { useT, type MessageKey } from "@/lib/i18n";
import "@/styles/profile.css";

const GOALS = ["collaborator", "co-author", "mentor", "mentee", "study group"];
const VIS_FIELDS: ProfileField[] = ["bio", "fields", "methods", "topics", "career_stage", "goals", "open_questions", "availability"];

/** The parts on screen: the three the server tracks, plus the optional matching questions when the server offers them
 * (saved through the matching module; skipping them saves nothing and nothing is asked again). */
type Step = Chapter | "match";
const WITH_MATCH: readonly Step[] = ["you", "intent", "match", "connect"];

interface Draft {
  display_name: string; bio: string; fields: string[]; methods: string[]; topics: string[]; career_stage: string;
  goals: string[]; open_questions: string[]; availability: string; visibility: Partial<Record<ProfileField, Visibility>>;
}

/** The part being filled in, kept until it is saved: a reload or a session that ran out loses nothing (lib/drafts.ts). */
interface Unsaved { chapter: Step; draft: Draft }
const UNSAVED = "onboarding";

function draftFrom(p: Profile): Draft {
  return {
    display_name: p.display_name ?? "", bio: p.bio ?? "", fields: p.fields, methods: p.methods, topics: p.topics,
    career_stage: p.career_stage ?? "", goals: p.goals, open_questions: p.open_questions, availability: p.availability ?? "",
    // Never assume "public" on the client: a field the server did not answer for stays at "matches" (review C4).
    visibility: Object.fromEntries(VIS_FIELDS.map((f) => [f, p.visibility?.[f] ?? "matches"])),
  };
}

function payload(chapter: Chapter, d: Draft): ProfileIn {
  if (chapter === "you") {
    return { ...(d.display_name.trim() ? { display_name: d.display_name.trim() } : {}), bio: d.bio, fields: d.fields,
      methods: d.methods, topics: d.topics, ...(d.career_stage ? { career_stage: d.career_stage } : {}) };
  }
  if (chapter === "intent") return { goals: d.goals, open_questions: d.open_questions, availability: d.availability };
  return { visibility: d.visibility };
}

/** One question group: a quiet card with a short heading, so each part reads as a few small questions. */
function Q({ title, children }: { title?: string; children: ReactNode }) {
  return <div className="ob-q">{title && <p className="ob-q-h">{title}</p>}{children}</div>;
}

function Loading() {
  return (
    <SkeletonGroup label="Loading your profile">
      {[0, 1, 2].map((i) => <div key={i} className="ob-q"><SkeletonShape width="30%" /><SkeletonShape variant="block" height={48} /></div>)}
    </SkeletonGroup>
  );
}

export function Onboarding({ onDone, onLater }: { onDone: () => void; onLater?: () => void }) {
  const t = useT();
  const linkResult = useFeedLinkResult();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [chapter, setChapter] = useState<Step>("you");
  const [saved, setSaved] = useState<Set<Step>>(new Set());
  const [resumed, setResumed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // The profile could not be read: nothing is shown or saved (saving defaults would overwrite what the member has,
  // visibility included) until a retry reads it.
  const [loadError, setLoadError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  // Optional: while it loads, when it fails and when it is switched off (the default) there is no such part.
  const answers = useQuery(["matching", "answers"], () => matching.answers());
  const mq = useAnswersDraft(answers.data);
  const steps: readonly Step[] = answers.data?.enabled ? WITH_MATCH : CHAPTERS;
  const i = steps.indexOf(chapter);
  const last = i === steps.length - 1;
  const set = (patch: Partial<Draft>) => {
    if (!draft) return;
    const next = { ...draft, ...patch };
    setDraft(next);
    saveDraft(UNSAVED, { chapter, draft: next } satisfies Unsaved);
  };

  useEffect(() => {  // start from what the server has: the sign-in name, and any part saved before a reload
    const ctrl = new AbortController();
    profile.me().then((p) => {
      if (ctrl.signal.aborted) return;
      setLoadError(null);
      const typed = loadDraft<Unsaved>(UNSAVED);
      setDraft({ ...draftFrom(p), ...typed?.draft });
      const ob = (p as Profile & { onboarding?: { chapters?: { chapter: Chapter; saved: boolean }[]; resume_chapter?: Chapter | null } }).onboarding;
      const done = new Set((ob?.chapters ?? []).filter((c) => c.saved).map((c) => c.chapter));
      setSaved(done);
      if (done.size > 0) {
        setResumed(true);
        setChapter(ob?.resume_chapter ?? "connect");
      }
      if (typed) { setResumed(true); setChapter(typed.chapter); }
    }).catch((e: unknown) => {
      if (!ctrl.signal.aborted) setLoadError(e instanceof Error && e.message ? e.message : t("common.error.load"));
    });
    return () => ctrl.abort();
  }, [t, attempt]);

  useEffect(() => { window.scrollTo({ top: 0 }); }, [chapter]);

  async function save(): Promise<boolean> {
    if (!draft) return false;
    if (chapter === "match" && !mq.dirty) return true;  // nothing answered: nothing to save
    setBusy(true);
    setError(null);
    try {
      if (chapter === "match") {
        await matching.saveAnswers(answersPayload(mq.draft));
        mq.saved();
        setSaved((s) => new Set([...s, chapter]));
        invalidate(["matching"]);
        return true;
      }
      await profile.saveChapter(chapter, payload(chapter, draft));
      saveDraft(UNSAVED, null);
      setSaved((s) => new Set([...s, chapter]));
      invalidate(["profile"], ["account"]);
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : t("ob.saveFailed"));
      return false;
    } finally {
      setBusy(false);
    }
  }

  /** Moving to another part saves this one first, so the preview and a resume never miss what was typed. */
  async function go(to: Step) {
    if (to !== chapter && (await save())) { setResumed(false); setChapter(to); }
  }

  async function next() {
    if (!(await save())) return;
    if (!last) {
      setResumed(false);
      setChapter(steps[i + 1]!);
      return;
    }
    try {
      await profile.finish();
      onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : t("ob.saveFailed"));
    }
  }

  async function later() {
    if (!(await save())) return;
    try {
      await profile.later();
      (onLater ?? onDone)();
    } catch (e) {
      setError(e instanceof Error ? e.message : t("ob.saveFailed"));
    }
  }

  const progress = Math.round(((i + (saved.has(chapter) ? 1 : 0.5)) / steps.length) * 100);
  return (
    <form className="ob" onSubmit={(e) => { e.preventDefault(); void next(); }} aria-labelledby="ob-title" aria-busy={busy}>
      <nav aria-label={t("ob.chapters")} className="ob-nav">
        <ol className={steps.length > 3 ? "ob-steps has-4" : "ob-steps"}>
          {steps.map((c, k) => (
            <li key={c} className={c === chapter ? "is-current" : saved.has(c) ? "is-done" : undefined}>
              <button type="button" aria-current={c === chapter ? "step" : undefined} disabled={busy || !draft} onClick={() => void go(c)}>
                <span className="ob-dot" aria-hidden="true">{saved.has(c) && c !== chapter ? "✓" : k + 1}</span>
                <span className="ob-ch-name">{t(`ob.ch.${c}` as MessageKey)}</span>
                {saved.has(c) ? <span className="sr-only"> {t("ob.savedMark")}</span> : null}
              </button>
            </li>
          ))}
        </ol>
        <div className="progress ob-progress" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={progress}
          aria-label={t("ob.chapterOf", { i: i + 1, n: steps.length })}>
          <div style={{ width: `${progress}%` }} />
        </div>
      </nav>

      <div className="ob-body" key={chapter}>
        {resumed && <p role="status" className="alert ob-resumed">{t("ob.resumed")}</p>}
        <p className="lbl">{t("ob.chapterOf", { i: i + 1, n: steps.length })}</p>
        <h1 id="ob-title">{t(`ob.ch.${chapter}` as MessageKey)}</h1>
        {!draft ? (loadError ? <ErrorState message={loadError} retryLabel={t("common.retry")}
          onRetry={() => { setLoadError(null); setAttempt((n) => n + 1); }} /> : <Loading />) : (
          <>
            {chapter === "you" && (
              <>
                <p className="ob-lead">{t("ob.minHint")}</p>
                <Q>
                  <div className="field">
                    <label htmlFor="ob-name">{t("ob.displayName")}</label>
                    <input id="ob-name" type="text" maxLength={200} autoComplete="name" value={draft.display_name} onChange={(e) => set({ display_name: e.target.value })} />
                  </div>
                  <div className="field">
                    <label htmlFor="ob-bio">{t("ob.bio")}</label>
                    <AutoTextarea id="ob-bio" maxLength={3000} value={draft.bio} onChange={(e) => set({ bio: e.target.value })} />
                  </div>
                </Q>
                <Q>
                  <ChipsInput id="fields" label={t("field.fields")} hint={t("ob.fieldsHint")} value={draft.fields} onChange={(v) => set({ fields: v })} />
                  <ChipsInput id="methods" label={t("field.methods")} hint={t("ob.methodsHint")} value={draft.methods} onChange={(v) => set({ methods: v })} />
                  <ChipsInput id="topics" label={t("field.topics")} value={draft.topics} onChange={(v) => set({ topics: v })} />
                </Q>
                <Q>
                  <div className="field">
                    <label htmlFor="career">{t("field.career_stage")}</label>
                    <Select id="career" value={draft.career_stage} onChange={(v) => set({ career_stage: v })} options={[{ value: "", label: t("ob.choose") }, ...CAREER_STAGES.map((c) => ({ value: String(c), label: t(`ob.career.${c}` as MessageKey) }))]} />
                  </div>
                </Q>
              </>
            )}
            {chapter === "intent" && (
              <>
                <Q>
                  <fieldset className="ob-fs">
                    <legend className="ob-q-h">{t("ob.lookingFor")}</legend>
                    <div className="pe-goals">
                      {GOALS.map((g) => (
                        <label key={g} className="pe-goal">
                          <input type="checkbox" checked={draft.goals.includes(g)}
                            onChange={(e) => set({ goals: e.target.checked ? [...draft.goals, g] : draft.goals.filter((x) => x !== g) })} />
                          <span>{t(`ob.goal.${g}` as MessageKey)}</span>
                        </label>
                      ))}
                    </div>
                  </fieldset>
                </Q>
                <Q>
                  <ChipsInput id="questions" label={t("ob.questions")} max={10} hint={t("ob.questionsHint")} value={draft.open_questions} onChange={(v) => set({ open_questions: v })} />
                </Q>
                <Q>
                  <div className="field">
                    <label htmlFor="availability">{t("ob.availability")}</label>
                    <AutoTextarea id="availability" maxLength={500} maxRows={5} value={draft.availability} onChange={(e) => set({ availability: e.target.value })} />
                  </div>
                </Q>
              </>
            )}
            {chapter === "match" && (
              <>
                <p className="ob-lead">{t("mq.intro")}</p>
                <div><button type="button" className="btn btn-sm" disabled={busy}
                  onClick={() => { setError(null); setChapter(steps[i + 1]!); }}>{t("ob.skipPart")}</button></div>
                <Q><MatchAnswersFields draft={mq.draft} change={mq.change} limits={answers.data?.limits} /></Q>
              </>
            )}
            {chapter === "connect" && (
              <>
                <Q>
                  <fieldset className="ob-fs">
                    <legend className="ob-q-h">{t("ob.title.visibility")}</legend>
                    <p className="small muted">{t("ob.visIntro")}</p>
                    <div className="st-vis">
                      {VIS_FIELDS.map((f) => (
                        <VisibilitySelect key={f} id={`vis-${f}`} label={t(`field.${f}` as MessageKey)}
                          value={(draft.visibility[f] ?? "matches") as Visibility}
                          onChange={(v) => set({ visibility: { ...draft.visibility, [f]: v } })} />
                      ))}
                    </div>
                  </fieldset>
                </Q>
                <VisibilityPreview visibility={draft.visibility} />
                <OverlapCard />
                <RecognitionCard />
                <VerifiedImportCard />
                <UnverifiedImportCard />
                <FeedLinkCard result={linkResult} />
              </>
            )}
          </>
        )}
        {error && <p role="alert" className="alert alert-error">{error}</p>}
      </div>

      <div className="ob-bar">
        {i > 0 && (
          <button type="button" className="btn btn-ghost ob-back" disabled={busy} onClick={() => void go(steps[i - 1]!)}>
            <span aria-hidden="true">←</span> {t("ob.back")}
          </button>
        )}
        <button type="button" className="btn btn-ghost ob-later" disabled={busy || !draft} onClick={() => void later()}>{t("ob.later")}</button>
        <button type="submit" className="btn btn-primary ob-next" disabled={busy || !draft}>{last ? t("ob.finish") : t("ob.saveContinue")}</button>
      </div>
    </form>
  );
}
