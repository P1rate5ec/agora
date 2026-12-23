"use client";
import { useId, useState } from "react";
import { matching } from "@/lib/api";
import type { MatchAnswers } from "@/lib/api/matching";
import type { ApiState } from "@/lib/useApi";
import { SectionHeading, toast } from "@/components/kit";
import { MatchAnswersFields, answersPayload, useAnswersDraft } from "@/components/MatchAnswersFields";
import { useT } from "@/lib/i18n";

/** The matching questions (GET/PUT /matching/answers) on Discover. The section is optional: it shows nothing while it
 * loads, when it fails, and when the server has the questions switched off (the default). Nothing is sent until the
 * member presses Save. */
export function MatchQuestions({ state, onSaved }: { state: ApiState<MatchAnswers>; onSaved: () => void }) {
  const t = useT();
  const id = useId();
  const { draft, change } = useAnswersDraft(state.data);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  if (state.error || !state.data?.enabled) return null;

  async function save() {
    setBusy(true);
    setError("");
    try {
      await matching.saveAnswers(answersPayload(draft));
      toast({ message: t("mq.saved"), tone: "success" });
      onSaved();
    } catch (e) {
      setError(e instanceof Error && e.message ? e.message : t("mq.failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="dc-saved" aria-labelledby={`${id}-h`}>
      <SectionHeading glyph="seek" id={`${id}-h`}>{t("mq.title")}</SectionHeading>
      <form className="dc-mq" onSubmit={(e) => { e.preventDefault(); void save(); }}>
        <p className="small muted dc-colleagues-note">{t("mq.intro")}</p>
        <MatchAnswersFields draft={draft} change={change} limits={state.data.limits} />
        <div className="dc-mq-foot">
          <button type="submit" className="btn btn-primary" disabled={busy}>{busy ? t("mq.saving") : t("mq.save")}</button>
          {error && <span role="alert" className="small alert-error">{error}</span>}
        </div>
      </form>
    </section>
  );
}
