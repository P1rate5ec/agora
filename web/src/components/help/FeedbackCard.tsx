"use client";
import { useState, type FormEvent } from "react";
import { ApiError } from "@/lib/api/http";
import { support } from "@/lib/api/support";
import { useT } from "@/lib/i18n";
import "@/styles/settings.css";

const RATINGS = [5, 4, 3, 2, 1] as const;

/** Settings > Help: one rating and an optional comment. Shown only here, never as a pop-up. It becomes a support ticket
 * with its own topic, so staff answer it in the same queue; `onSent` lets the list of requests below show it. */
export function FeedbackCard({ onSent }: { onSent?: () => void }) {
  const t = useT();
  const [rating, setRating] = useState<number | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (rating === null) return setError(t("feedback.pick"));
    setError(null);
    setBusy(true);
    try {
      await support.feedback(rating, text);
      setDone(true);
      onSent?.();
    } catch (err) {
      setError(err instanceof ApiError && err.message ? err.message : t("feedback.failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card stack" aria-labelledby="feedback-h">
      <h2 id="feedback-h" className="gh">{t("feedback.title")}</h2>
      <div role="status">{done && <p className="flush">{t("feedback.done")}</p>}</div>
      {!done && (
        <form className="stack" onSubmit={submit} noValidate aria-labelledby="feedback-h">
          <p className="small muted flush">{t("feedback.intro")}</p>
          <fieldset className="field fb-rate">
            <legend>{t("feedback.rating")}</legend>
            {RATINGS.map((r) => (
              <label key={r} className="check">
                <input type="radio" name="feedback-rating" value={r} checked={rating === r} onChange={() => { setRating(r); setError(null); }} />
                {t(`feedback.r${r}`)}
              </label>
            ))}
          </fieldset>
          <div className="field">
            <label htmlFor="feedback-text">{t("feedback.text")}</label>
            <textarea id="feedback-text" rows={4} value={text} maxLength={5000} onChange={(e) => setText(e.target.value)} />
          </div>
          {error && <p role="alert" className="alert alert-error flush">{error}</p>}
          <div className="row"><button type="submit" className="btn btn-primary" disabled={busy}>{busy ? t("feedback.sending") : t("feedback.send")}</button></div>
        </form>
      )}
    </section>
  );
}
