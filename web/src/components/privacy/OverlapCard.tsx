"use client";
import { matching } from "@/lib/api";
import { useT } from "@/lib/i18n";
import { MatchingSwitchCard } from "./MatchingSwitchCard";

/** "Show what we have in common" (GET/PUT /matching/overlap): what match cards about me may name. */
export function OverlapCard() {
  const t = useT();
  return (
    <MatchingSwitchCard id="overlap"
      load={async () => { const r = await matching.overlap(); return { enabled: r.enabled, on: r.shown !== false }; }}
      save={matching.setOverlap}
      words={{
        title: t("overlap.title"), label: t("overlap.label"), hint: t("overlap.hint"),
        savedOn: t("overlap.savedOn"), savedOff: t("overlap.savedOff"), failed: t("overlap.failed"),
        loadFailed: t("overlap.loadFailed"),
      }}>
      <p className="small muted">{t("overlap.off")}</p>
      <p className="small muted">{t("overlap.limits")}</p>
    </MatchingSwitchCard>
  );
}
