"use client";
import { useEffect, useState } from "react";
import { matching } from "@/lib/api";
import type { NewFit } from "@/lib/api/matching";
import type { ApiState } from "@/lib/useApi";
import { invalidate } from "@/lib/queryCache";
import { ErrorState, SwitchRow, toast } from "@/components/kit";
import { Glyph } from "@/components/Glyph";
import { useT } from "@/lib/i18n";

/** "Tell me when new people fit my work" (GET/PUT /matching/new-fit). Applies at once. Shows nothing while it loads and
 * when the server does not offer it (the default). */
export function NewFitCard({ state }: { state: ApiState<NewFit> }) {
  const t = useT();
  const [on, setOn] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the switch starts from what the server has saved
    if (state.data?.enabled) setOn(state.data.wanted === true);
  }, [state.data]);
  if (!state.error && !state.data?.enabled) return null;

  async function change(next: boolean) {
    if (busy) return;
    setOn(next);
    setBusy(true);
    setError("");
    try {
      await matching.setNewFit(next);
      invalidate(["matching", "new-fit"]);
      toast({ message: t(next ? "newfit.savedOn" : "newfit.savedOff"), tone: "success" });
    } catch (e) {
      setOn(!next);
      setError(e instanceof Error && e.message ? e.message : t("newfit.failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card stack" aria-labelledby="newfit-h" aria-busy={busy}>
      <h2 id="newfit-h" className="gh"><Glyph k="seek" />{t("newfit.title")}</h2>
      {state.error ? <ErrorState message={t("newfit.loadFailed")} retryLabel={t("common.retry")} onRetry={state.reload} /> : (
        <>
          <SwitchRow id="newfit" label={t("newfit.label")} hint={t("newfit.hint")} checked={on} aria-disabled={busy}
            onChange={(e) => void change(e.target.checked)} />
          <p className="small muted">{t("newfit.private")}</p>
          {error && <p role="alert" className="alert alert-error">{error}</p>}
        </>
      )}
    </section>
  );
}
