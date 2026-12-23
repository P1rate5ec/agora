"use client";
import Link from "next/link";
import { useRef, useState } from "react";
import { matching } from "@/lib/api";
import type { EmptyStateStep } from "@/lib/api/matching";
import { invalidate } from "@/lib/queryCache";
import { useApi } from "@/lib/useApi";
import { useLang, useT } from "@/lib/i18n";
import type { GlyphName } from "@/lib/glyphs";
import { EmptyState, Skeleton, toast } from "@/components/kit";
import { Glyph } from "@/components/Glyph";

const STEP_GLYPH: Record<string, GlyphName> = {
  open_profile: "private", complete_profile: "write", undo_skips: "again", new_fit_notice: "bell", communities: "group",
  questions: "question",
};
/** Steps that only ask the server again: shown as the plain button under the text, not as a row. */
const RELOADS = new Set(["show_more", "check_again"]);

/** Discover with nobody left to show: why (GET /matching/empty-state) and what helps. The words come from the API, the
 * same as in the phone app. When it cannot be read, one sentence that is always true and a way to try again. */
export function EmptyDiscover({ onReload, onRestored }: { onReload: () => void; onRestored: () => void }) {
  const t = useT();
  const [lang] = useLang();
  const state = useApi(() => matching.emptyState(lang), [lang]);  // never a kept copy: an old reason would be wrong
  const [busy, setBusy] = useState<string | null>(null);
  const top = useRef<HTMLDivElement>(null);
  const again = () => { onReload(); state.reload(); };

  /** Runs an action step. The row it came from goes away, so the focus moves to the reason above it. */
  async function run(kind: string, call: () => Promise<unknown>, done: string, then: () => void) {
    if (busy) return;
    setBusy(kind);
    try {
      await call();
      toast({ message: done, tone: "success" });
      top.current?.focus({ preventScroll: true });
      then();
    } catch (e) {
      toast({ message: e instanceof Error && e.message ? e.message : t("disc.empty.failed"), tone: "error" });
    } finally {
      setBusy(null);
    }
  }
  function act(s: EmptyStateStep) {
    if (s.kind === "undo_skips") void run(s.kind, () => matching.unskipAll(), t("disc.empty.restored"), () => { onRestored(); state.reload(); });
    else if (s.kind === "new_fit_notice") {
      void run(s.kind, () => matching.setNewFit(true), t("newfit.savedOn"), () => { invalidate(["matching", "new-fit"]); state.reload(); });
    }
  }

  if (state.error && !state.data) {
    return <EmptyState glyph="seek" title={t("disc.empty.title")} text={t("disc.empty.text")}
      actions={[{ label: t("disc.empty.again"), onClick: again }, { label: t("disc.empty.profile"), href: "/profile/edit" }]} />;
  }
  if (!state.data) return <Skeleton variant="row" count={2} />;

  const { title, text, facts, steps } = state.data;
  const reload = steps.find((s) => RELOADS.has(s.kind));
  // An action this version does not know is left out rather than shown as a button that does nothing.
  const rows = steps.filter((s) => !RELOADS.has(s.kind) && (s.path || s.kind === "undo_skips" || s.kind === "new_fit_notice"));
  return (
    <div className="dc-empty" ref={top} tabIndex={-1} role="group" aria-label={title}>
      <EmptyState glyph="seek" title={title} text={text} actions={reload ? [{ label: reload.label, onClick: again }] : []} />
      {facts.length > 0 && (
        <ul className="dc-empty-facts" aria-label={t("disc.empty.facts")}>{facts.map((f) => <li key={f.kind}>{f.text}</li>)}</ul>
      )}
      {rows.length > 0 && (
        <section className="dc-empty-next" aria-labelledby="dc-empty-next-h">
          <h3 id="dc-empty-next-h" className="dc-empty-h">{t("disc.empty.next")}</h3>
          <ul className="card dc-next">
            {rows.map((s) => {
              const inner = (
                <>
                  <Glyph k={STEP_GLYPH[s.kind] ?? "point"} className="dc-next-glyph" />
                  <span className="dc-next-text">
                    <span className="dc-next-label">{s.label}</span>
                    {s.hint && <span className="dc-next-hint">{s.hint}</span>}
                  </span>
                  {s.path && <span className="dc-next-chev" aria-hidden="true">›</span>}
                </>
              );
              return (
                <li key={s.kind}>
                  {s.path ? <Link href={s.path} className="dc-next-row press">{inner}</Link>
                    : <button type="button" className="dc-next-row press" aria-disabled={busy !== null} aria-busy={busy === s.kind}
                        onClick={() => act(s)}>{inner}</button>}
                </li>
              );
            })}
          </ul>
        </section>
      )}
    </div>
  );
}
