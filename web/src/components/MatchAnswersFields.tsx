"use client";
import { useEffect, useId, useState } from "react";
import type { AnswerLevel, MatchAnswers, MatchQuestion, WishImportance } from "@/lib/api/matching";
import { SegmentedControl } from "./kit";
import { Select } from "./kit/Select";
import { useT, type MessageKey } from "@/lib/i18n";
import "@/styles/matchanswers.css";

const LEVELS: AnswerLevel[] = ["matching", "shown", "off"];
const IMPORTANCE: WishImportance[] = ["low", "normal", "high"];
const NO_PREFERENCE = 3;

export interface AnswersDraft {
  offers: string; wants: string; importance: Record<string, WishImportance>; distance: number;
  levels: Record<MatchQuestion, AnswerLevel>;
}

const toLines = (text: string) => {
  const seen = new Set<string>();
  return text.split("\n").map((l) => l.trim().replace(/\s+/g, " ")).filter((l) => {
    const k = l.toLowerCase();
    if (!l || seen.has(k)) return false;
    seen.add(k);
    return true;
  });
};

function draftFrom(d: MatchAnswers | undefined): AnswersDraft {
  const level = (q: MatchQuestion): AnswerLevel => d?.levels?.[q] ?? "matching";  // nobody sees an answer by default
  return {
    offers: (d?.offers ?? []).join("\n"), wants: (d?.wants ?? []).join("\n"),
    importance: Object.fromEntries(Object.entries(d?.importance ?? {}).map(([k, v]) => [k.toLowerCase(), v])),
    distance: d?.distance ?? NO_PREFERENCE,
    levels: { offers: level("offers"), wants: level("wants"), importance: level("importance"), distance: level("distance") },
  };
}

/** What is sent: everything on screen, with an importance for every wish that is still in the list. */
export function answersPayload(d: AnswersDraft) {
  const wants = toLines(d.wants);
  return { offers: toLines(d.offers), wants, distance: d.distance, levels: d.levels,
    importance: Object.fromEntries(wants.map((w) => [w, d.importance[w.toLowerCase()] ?? "normal"])) };
}

/** The form state, started from what the server has saved. `dirty`: the member changed something. */
export function useAnswersDraft(data: MatchAnswers | undefined) {
  const [draft, setDraft] = useState<AnswersDraft>(() => draftFrom(data));
  const [dirty, setDirty] = useState(false);
  useEffect(() => {
    if (!data?.enabled) return;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the form starts from what the server has saved
    setDraft(draftFrom(data));
    setDirty(false);
  }, [data]);
  return { draft, dirty, change: (patch: Partial<AnswersDraft>) => { setDraft((d) => ({ ...d, ...patch })); setDirty(true); },
    saved: () => setDirty(false) };
}

/** The matching questions as form fields (Discover and onboarding): what you offer, what you look for and how much
 * each wish matters, and how far from your field to look. Every answer has its own choice of who it is for. */
export function MatchAnswersFields({ draft, change, limits }: {
  draft: AnswersDraft; change: (patch: Partial<AnswersDraft>) => void; limits?: { items: number; length: number };
}) {
  const t = useT();
  const id = useId();
  const max = limits?.items ?? 8;
  const wishes = toLines(draft.wants).slice(0, max);

  const level = (q: MatchQuestion, about: string) => (
    <div className="mq-level">
      <label htmlFor={`${id}-${q}-level`} className="small">{t("mq.level")}<span className="sr-only"> ({about})</span></label>
      <Select id={`${id}-${q}-level`} label={t("mq.level")} value={draft.levels[q]}
        onChange={(v) => change({ levels: { ...draft.levels, [q]: v as AnswerLevel } })}
        options={LEVELS.map((l) => ({ value: l, label: t(`mq.level.${l}` as MessageKey) }))} />
    </div>
  );
  const list = (q: "offers" | "wants") => (
    <div>
      <label htmlFor={`${id}-${q}`}>{t(`mq.${q}` as MessageKey)}</label>
      <textarea id={`${id}-${q}`} className="input" value={draft[q]} aria-describedby={`${id}-${q}-hint`}
        onChange={(e) => change({ [q]: e.target.value })} />
      <span id={`${id}-${q}-hint`} className="small muted">{t(`mq.${q}.hint` as MessageKey, { n: max })}</span>
      <span role="status" className="small">{toLines(draft[q]).length > max ? t("mq.tooMany", { n: max }) : ""}</span>
    </div>
  );

  return (
    <div className="mq">
      <div className="mq-row">{list("offers")}{level("offers", t("mq.offers"))}</div>
      <div className="mq-row">{list("wants")}{level("wants", t("mq.wants"))}</div>
      {wishes.length > 0 && (
        <div className="mq-row" role="group" aria-labelledby={`${id}-imp`}>
          <p id={`${id}-imp`} className="mq-h">{t("mq.importance")}</p>
          <ul className="mq-wishes">
            {wishes.map((w) => (
              <li key={w.toLowerCase()}>
                <span className="mq-wish">{w}</span>
                <SegmentedControl size="sm" label={t("mq.importance.of", { wish: w })} value={draft.importance[w.toLowerCase()] ?? "normal"}
                  onChange={(v) => change({ importance: { ...draft.importance, [w.toLowerCase()]: v as WishImportance } })}
                  options={IMPORTANCE.map((v) => ({ value: v, label: t(`mq.importance.${v}` as MessageKey) }))} />
              </li>
            ))}
          </ul>
          {level("importance", t("mq.importance"))}
        </div>
      )}
      <div className="mq-row">
        <label htmlFor={`${id}-far`}>{t("mq.distance")}</label>
        <input id={`${id}-far`} className="mq-range" type="range" min={1} max={5} step={1} value={draft.distance}
          aria-valuetext={t(`mq.distance.${draft.distance}` as MessageKey)} aria-describedby={`${id}-far-hint`}
          onChange={(e) => change({ distance: Number(e.target.value) })} />
        <span className="mq-ends small muted" aria-hidden="true"><span>{t("mq.distance.near")}</span><span>{t("mq.distance.far")}</span></span>
        <output htmlFor={`${id}-far`} aria-hidden="true">{t(`mq.distance.${draft.distance}` as MessageKey)}</output>
        <span id={`${id}-far-hint`} className="small muted">{t("mq.distance.hint")}</span>
        {level("distance", t("mq.distance"))}
      </div>
    </div>
  );
}
