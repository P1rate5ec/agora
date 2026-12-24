"use client";
import { useEffect, useState, type ReactNode } from "react";
import { useApi } from "@/lib/useApi";
import { invalidate } from "@/lib/queryCache";
import { ErrorState, SwitchRow, toast } from "@/components/kit";
import { Glyph } from "@/components/Glyph";
import { useT } from "@/lib/i18n";

interface Words {
  title: string; label: string; hint: string; savedOn: string; savedOff: string; failed: string; loadFailed: string;
}

/** One yes-or-no matching setting of the member. Applies at once, like the other switches. Shows nothing while it loads
 * and when the server does not offer the setting (`enabled: false`). */
export function MatchingSwitchCard({ id, words, load, save, children }: {
  id: string;
  words: Words;
  load: () => Promise<{ enabled: boolean; on: boolean }>;
  save: (on: boolean) => Promise<unknown>;
  children?: ReactNode;
}) {
  const t = useT();
  const state = useApi(load);
  const [on, setOn] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the switch starts from what the server has saved
    if (state.data?.enabled) setOn(state.data.on);
  }, [state.data]);
  if (!state.error && !state.data?.enabled) return null;

  async function change(next: boolean) {
    if (busy) return;
    setOn(next);
    setBusy(true);
    setError("");
    try {
      await save(next);
      invalidate(["matching"]);
      toast({ message: next ? words.savedOn : words.savedOff, tone: "success" });
    } catch (e) {
      setOn(!next);
      setError(e instanceof Error && e.message ? e.message : words.failed);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card stack" aria-labelledby={`${id}-h`} aria-busy={busy}>
      <h2 id={`${id}-h`} className="gh"><Glyph k="private" />{words.title}</h2>
      {state.error ? <ErrorState message={words.loadFailed} retryLabel={t("common.retry")} onRetry={state.reload} /> : (
        <>
          <SwitchRow id={id} label={words.label} hint={words.hint} checked={on}
            aria-disabled={busy} onChange={(e) => void change(e.target.checked)} />
          {children}
          {error && <p role="alert" className="alert alert-error">{error}</p>}
        </>
      )}
    </section>
  );
}
