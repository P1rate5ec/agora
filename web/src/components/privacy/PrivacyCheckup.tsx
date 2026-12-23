"use client";
// Privacy checkup: a five-step guided walk through the settings that decide who sees and finds you.
// API: lib/api/privacy.ts (services/agora/modules/account/privacy_routes.py).
import { useState, type ReactNode } from "react";
import Link from "next/link";
import { BottomSheet } from "@/components/kit";
import { SettingsRow } from "@/components/settings/Rows";
import { SwitchRow } from "@/components/kit/Controls";
import { privacy, type PrivacyPrefs } from "@/lib/api/privacy";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";

const STEPS = ["Your profile", "How people find you", "Your activity", "AI and your content", "Security"] as const;

/** M11: the checkup is a row on the Privacy screen ("Run checkup ›") that opens the five steps in a sheet; the
 * field-by-field visibility list stays on the screen itself. */
export function PrivacyCheckup() {
  const [open, setOpen] = useState(false);
  return (
    <section id="privacy-checkup" className="card st-rows" aria-labelledby="checkup-h">
      <h2 id="checkup-h" className="sr-only">Privacy checkup</h2>
      <SettingsRow glyph="diagnose" title="Run privacy checkup" summary="Five short steps through who sees and finds you"
        expanded={open} onClick={() => setOpen(true)} />
      <BottomSheet open={open} onClose={() => setOpen(false)} title="Privacy checkup" width={520}>
        {open && <CheckupBody onLeave={() => setOpen(false)} />}
      </BottomSheet>
    </section>
  );
}

function CheckupBody({ onLeave }: { onLeave: () => void }) {
  const state = useApi(() => privacy.get());
  return <Async state={state} skeleton="field" skeletonCount={2}>{(p) => <Steps initial={p} onLeave={onLeave} />}</Async>;
}

function Toggle({ id, checked, onChange, children, hint }: {
  id: string; checked: boolean; onChange: (v: boolean) => void; children: ReactNode; hint: string;
}) {
  return (
    <SwitchRow id={id} label={children} hint={hint} checked={checked} onChange={(e) => onChange(e.target.checked)} />
  );
}

function Steps({ initial, onLeave }: { initial: PrivacyPrefs; onLeave: () => void }) {
  const [step, setStep] = useState(0);
  const [prefs, setPrefs] = useState(initial);
  const [msg, setMsg] = useState<string | null>(null);
  const save = async (patch: Partial<PrivacyPrefs>) => {
    setPrefs({ ...prefs, ...patch });
    try {
      const out = await privacy.set(patch);
      setPrefs({ discoverable_by_email: out.discoverable_by_email, search_engine_indexing: out.search_engine_indexing,
        show_online_status: out.show_online_status, read_receipts: out.read_receipts,
        ...(typeof out.appear_in_search === "boolean" ? { appear_in_search: out.appear_in_search } : {}) });
      setMsg("Saved.");
    } catch (e) {
      setPrefs(prefs);
      setMsg(e instanceof Error ? e.message : "Could not save. Please try again.");
    }
  };
  const last = step === STEPS.length - 1;
  return (
    <div className="stack">
      <p className="small muted pc-step" aria-live="polite">Step {step + 1} of {STEPS.length}: {STEPS[step]}</p>
      <ol className="pc-dots" aria-label="Checkup steps">
        {STEPS.map((st, i) => (
          <li key={st}><button type="button" className="pc-dot" aria-current={i === step ? "step" : undefined}
            aria-label={`${i + 1}. ${st}`} onClick={() => { setStep(i); setMsg(null); }}><span aria-hidden="true" /></button></li>
        ))}
      </ol>
      <div className="stack" role="group" aria-label={STEPS[step]}>
        {step === 0 && (
          <>
            <h3 className="pc-h">Who sees your profile fields</h3>
            <p className="small">Each field of your profile (bio, fields, topics, goals and more) can be public, for followers, for your matches only, or just for you.</p>
            <p><Link href="/settings/privacy#privacy" onClick={onLeave}>Review who sees each field</Link></p>
          </>
        )}
        {step === 1 && (
          <>
            <h3 className="pc-h">How people can find you</h3>
            {typeof prefs.appear_in_search === "boolean" && (
              <Toggle id="pc-search" checked={prefs.appear_in_search} onChange={(v) => save({ appear_in_search: v })}
                hint="Off: other members do not find you when they search for people. Your connections and groups still see you.">
                Show me in people search</Toggle>
            )}
            <Toggle id="pc-email" checked={prefs.discoverable_by_email} onChange={(v) => save({ discoverable_by_email: v })}
              hint="Off: someone who knows your e-mail address cannot use it to find your profile.">
              Let people who know my e-mail address find me</Toggle>
            <Toggle id="pc-index" checked={prefs.search_engine_indexing} onChange={(v) => save({ search_engine_indexing: v })}
              hint="Off: search engines are asked not to list your public profile.">
              Let search engines show my public profile</Toggle>
          </>
        )}
        {step === 2 && (
          <>
            <h3 className="pc-h">Your activity</h3>
            <Toggle id="pc-online" checked={prefs.show_online_status} onChange={(v) => save({ show_online_status: v })}
              hint="Off: others do not see when you are active in chat.">
              Show when I am online</Toggle>
            <Toggle id="pc-receipts" checked={prefs.read_receipts} onChange={(v) => save({ read_receipts: v })}
              hint="Off: others do not see when you have read their messages, and you do not see theirs.">
              Send read receipts</Toggle>
          </>
        )}
        {step === 3 && (
          <>
            <h3 className="pc-h">AI and your content</h3>
            <p className="small">AI is off by default for your private content, and Agora never trains AI on it. You decide what AI features and agents may read.</p>
            <p><Link href="/settings/feed#ai" onClick={onLeave}>Review AI settings</Link></p>
          </>
        )}
        {step === 4 && (
          <>
            <h3 className="pc-h">Keep your account safe</h3>
            <p className="small">Check your sign-in methods, two-step sign-in, recovery codes and the devices signed in to your account.</p>
            <p><Link href="/settings/account#security" onClick={onLeave}>Review security</Link></p>
          </>
        )}
      </div>
      <p role="status" className="small muted" style={{ margin: 0 }}>{msg}</p>
      <div className="pc-nav">
        <button type="button" className="btn btn-ghost" disabled={step === 0} onClick={() => { setStep(step - 1); setMsg(null); }}>Back</button>
        <button type="button" className="btn btn-primary" onClick={() => { setStep(last ? 0 : step + 1); setMsg(last ? "Checkup done. You can run it again any time." : null); }}>
          {last ? "Finish" : "Next"}</button>
      </div>
    </div>
  );
}
