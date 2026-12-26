"use client";
import { useState } from "react";
import { useFeatureOff } from "@/lib/useFeatures";
import { SwitchRow } from "@/components/kit";

/** The asker's one-time rating. It names nobody unless they choose to sign a thank-you. */
export function Rate({ onRate }: { onRate: (helpful: boolean, showName: boolean, note: string) => Promise<void> }) {
  const [wantsName, setNamed] = useState(false);
  const [note, setNote] = useState("");
  const noThanks = useFeatureOff("assists"); // the thank-you is written there
  const named = wantsName && !noThanks;
  const [busy, setBusy] = useState(false);
  const rate = async (yes: boolean) => {
    setBusy(true);
    await onRate(yes, yes && named, yes && named ? note.trim() : "");
    setBusy(false);
  };
  return (
    <section className="card mp-card" aria-label="Was it helpful?">
      <h2>Was it helpful?</h2>
      <p className="small muted">They see that it helped, not who asked.</p>
      {!noThanks && <SwitchRow label="Thank them with my name" hint="Puts a thank-you from you on their profile. They then know the question was yours."
        checked={named} onChange={(e) => setNamed(e.target.checked)} />}
      {named && (
        <div className="field"><label htmlFor="so-thanks">A few words (optional)</label>
          <input id="so-thanks" type="text" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} aria-describedby="so-thanks-hint" />
          <span id="so-thanks-hint" className="hint">Leave out anything private about your question.</span></div>
      )}
      <div className="mp-acts">
        <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={() => void rate(true)}>Yes, it helped</button>
        <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void rate(false)}>Not really</button>
      </div>
    </section>
  );
}
