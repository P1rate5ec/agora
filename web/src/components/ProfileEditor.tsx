"use client";
import Link from "next/link";
import { Select } from "@/components/kit/Select";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { profile, type Profile, type ProfileField } from "@/lib/api/profile";
import type { Visibility } from "@/lib/api/types";
import { useApi } from "@/lib/useApi";
import { isMessageKey, useT } from "@/lib/i18n";
import { BottomSheet, toast } from "./kit";
import { Glyph } from "./Glyph";
import type { GlyphName } from "@/lib/glyphs";
import { VisibilitySelect } from "./VisibilitySelect";
import { ChipsInput } from "./profile/ChipsInput";
import { AutoTextarea } from "./profile/AutoTextarea";
import type { EditSection } from "./ProfileView";
import "@/styles/profile.css";

const CAREER = ["undergrad", "masters", "phd", "postdoc", "faculty", "industry", "independent", "other"];
const GOALS = ["collaborator", "co-author", "mentor", "mentee", "study group"];
const cap = (v: string) => v.charAt(0).toUpperCase() + v.slice(1);
const FIRST: Record<EditSection, string> = {
  basics: "pe-name", research: "pe-fields", intent: "pe-goal-0", questions: "pe-questions", availability: "pe-avail",
};

function Group({ id, title, glyph, children }: { id: EditSection; title: string; glyph: GlyphName; children: ReactNode }) {
  return (
    <fieldset className="card pe-group" id={`pe-sec-${id}`}>
      <legend className="pe-legend"><Glyph k={glyph} size="sm" />{title}</legend>
      {children}
    </fieldset>
  );
}

/** Profile editor: sections, growing text boxes, chips for lists and a who-sees-this control under each field.
 * Cancel and Save sit in an opaque bar pinned above the phone bottom nav (never over the fields); Save is only active
 * when something changed. Leaving with
 * unsaved changes asks first (Cancel here, and the browser's own prompt on reload or tab close). */
export function ProfileEditor({ initial, onSaved, onCancel, focus }: {
  initial: Profile; onSaved: (p: Profile) => void; onCancel: () => void; focus?: EditSection;
}) {
  const t = useT();
  const [p, setP] = useState(initial);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirmLeave, setConfirmLeave] = useState(false);
  const formRef = useRef<HTMLFormElement>(null);
  const tax = useApi(() => Promise.all((["fields", "methods", "topics"] as const).map((k) => profile.taxonomy(k).then((r) => r.items).catch(() => []))));
  const dirty = useMemo(() => JSON.stringify(p) !== JSON.stringify(initial), [p, initial]);
  const set = (patch: Partial<Profile>) => setP((x) => ({ ...x, ...patch }));
  const vis = (f: ProfileField): Visibility => p.visibility?.[f] ?? "matches";
  const setVis = (f: ProfileField) => (v: Visibility) => set({ visibility: { ...p.visibility, [f]: v } });
  const V = (f: ProfileField, label: string) => (
    <VisibilitySelect compact id={`pe-vis-${f}`} label={label} value={vis(f)} onChange={setVis(f)} />
  );

  useEffect(() => {
    if (!focus) return;
    const el = document.getElementById(FIRST[focus]);
    el?.scrollIntoView({ block: "center" });
    el?.focus({ preventScroll: true });
  }, [focus]);

  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const { display_name, bio, fields, methods, topics, goals, open_questions, availability, career_stage, timezone, visibility } = p;
      const saved = await profile.update({ display_name, bio, fields, methods, topics, goals, open_questions, availability, career_stage, timezone, visibility });
      toast({ message: "Profile saved", tone: "success" });
      onSaved(saved);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save");
    } finally {
      setBusy(false);
    }
  }
  const cancel = () => (dirty ? setConfirmLeave(true) : onCancel());
  const [fieldsS, methodsS, topicsS] = tax.data ?? [];

  return (
    <form ref={formRef} className="pe" onSubmit={save} aria-label="Edit profile">

      <Group id="basics" title="Basics" glyph="person">
        <div className="field">
          <label htmlFor="pe-name">Display name</label>
          <input id="pe-name" type="text" required maxLength={200} autoComplete="name" value={p.display_name} onChange={(e) => set({ display_name: e.target.value })} />
        </div>
        <div className="field">
          <label htmlFor="pe-bio">Bio</label>
          <AutoTextarea id="pe-bio" maxLength={3000} value={p.bio} onChange={(e) => set({ bio: e.target.value })}
            placeholder="What you work on, in a sentence or two" />
          {/* M22: the count sits under the text box; it only shows near the limit. */}
          {p.bio.length > 2700 && <span className="small muted pe-count" aria-live="polite">{3000 - p.bio.length} characters left</span>}
          {V("bio", "Bio")}
        </div>
      </Group>

      <Group id="research" title="Research" glyph="study">
        <ChipsInput id="pe-fields" label="Fields" value={p.fields} onChange={(v) => set({ fields: v })} suggestions={fieldsS} />
        {V("fields", "Fields")}
        <ChipsInput id="pe-methods" label="Methods" value={p.methods} onChange={(v) => set({ methods: v })} suggestions={methodsS} />
        {V("methods", "Methods")}
        <ChipsInput id="pe-topics" label="Topics" value={p.topics} onChange={(v) => set({ topics: v })} suggestions={topicsS} />
        {V("topics", "Topics")}
        <div className="field">
          <label htmlFor="pe-career">Career stage</label>
          <Select id="pe-career" value={p.career_stage ?? ""} onChange={(v) => set({ career_stage: v || null })} options={[{ value: "", label: "Not set" }, ...CAREER.map((c) => ({ value: String(c), label: t(`ob.career.${c}` as never) })), ...(p.career_stage && !CAREER.includes(p.career_stage) ? [{ value: String(p.career_stage), label: p.career_stage }] : [])]} />
          {V("career_stage", "Career stage")}
        </div>
      </Group>

      <Group id="intent" title="Looking for" glyph="seek">
        <div className="pe-goals" role="group" aria-label="Goals">
          {[...GOALS, ...p.goals.filter((g) => !GOALS.includes(g))].map((g, i) => (
            <label key={g} className="pe-goal">
              <input id={`pe-goal-${i}`} type="checkbox" checked={p.goals.includes(g)}
                onChange={(e) => set({ goals: e.target.checked ? [...p.goals, g] : p.goals.filter((x) => x !== g) })} />
              <span>{cap(isMessageKey(`ob.goal.${g}`) ? t(`ob.goal.${g}` as never) : g)}</span>
            </label>
          ))}
        </div>
        {V("goals", "Goals")}
      </Group>

      <Group id="questions" title="Open questions" glyph="question">
        <ChipsInput id="pe-questions" label="Open questions" hint="Up to 10. What are you stuck on?" max={10} value={p.open_questions}
          onChange={(v) => set({ open_questions: v })} placeholder="Type a question and press Enter" />
        {V("open_questions", "Open questions")}
      </Group>

      <Group id="availability" title="Availability" glyph="wait">
        <div className="field">
          <label htmlFor="pe-avail">Availability</label>
          <AutoTextarea id="pe-avail" maxLength={500} maxRows={5} value={p.availability ?? ""} onChange={(e) => set({ availability: e.target.value })}
            placeholder="e.g. Tuesday afternoons, CET" />
          {V("availability", "Availability")}
        </div>
      </Group>
      <p className="small muted">Who sees your languages and links: <Link href="/settings/privacy">Settings › Privacy</Link>.</p>

      {error && <p role="alert" className="alert alert-error">{error}</p>}
      <div className={`pe-bar${dirty ? " is-dirty" : ""}`}>
        <span className="small muted pe-bar-note" aria-live="polite">{dirty ? "Unsaved changes" : "No changes"}</span>
        <button type="button" className="btn btn-ghost" onClick={cancel}>Cancel</button>
        <button type="submit" className="btn btn-primary" disabled={busy || !dirty}>{busy ? "Saving…" : "Save"}</button>
      </div>
      <BottomSheet open={confirmLeave} onClose={() => setConfirmLeave(false)} title="Discard your changes?" width={420}
        description="What you changed here has not been saved."
        footer={<div className="pe-confirm">
          <button type="button" className="btn" onClick={() => setConfirmLeave(false)}>Keep editing</button>
          <button type="button" className="btn btn-danger" onClick={() => { setConfirmLeave(false); onCancel(); }}>Discard</button>
        </div>} />
    </form>
  );
}
