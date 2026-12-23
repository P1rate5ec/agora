"use client";
import { useEffect, useState } from "react";
import { matching } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { invalidate } from "@/lib/queryCache";
import { ErrorState, SwitchRow, toast } from "@/components/kit";
import { Glyph } from "@/components/Glyph";
import { useT } from "@/lib/i18n";

/** "Let co-authors recognise me" (GET/PUT /matching/recognition). Applies at once, like the other switches. Shows
 * nothing while it loads and when the server does not offer the setting (the default). */
export function RecognitionCard() {
  const t = useT();
  const state = useApi(() => matching.recognition());
  const [on, setOn] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the switch starts from what the server has saved
    if (state.data?.enabled) setOn(state.data.recognised !== false);
  }, [state.data]);
  if (!state.error && !state.data?.enabled) return null;

  async function change(next: boolean) {
    if (busy) return;
    setOn(next);
    setBusy(true);
    setError("");
    try {
      await matching.setRecognition(next);
      invalidate(["matching"]);
      toast({ message: t(next ? "recog.savedOn" : "recog.savedOff"), tone: "success" });
    } catch (e) {
      setOn(!next);
      setError(e instanceof Error && e.message ? e.message : t("recog.failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card stack" aria-labelledby="recognition-h" aria-busy={busy}>
      <h2 id="recognition-h" className="gh"><Glyph k="private" />{t("recog.title")}</h2>
      {state.error ? <ErrorState message={t("recog.loadFailed")} retryLabel={t("common.retry")} onRetry={state.reload} /> : (
        <>
          <SwitchRow id="recognition" label={t("recog.label")} hint={t("recog.hint")} checked={on}
            aria-disabled={busy} onChange={(e) => void change(e.target.checked)} />
          <p className="small muted">{t("recog.off")}</p>
          <p className="small muted">{t("recog.limits")}</p>
          {error && <p role="alert" className="alert alert-error">{error}</p>}
        </>
      )}
    </section>
  );
}
