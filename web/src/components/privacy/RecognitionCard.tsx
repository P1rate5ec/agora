"use client";
import { matching } from "@/lib/api";
import { useT } from "@/lib/i18n";
import { MatchingSwitchCard } from "./MatchingSwitchCard";

/** "Let co-authors recognise me" (GET/PUT /matching/recognition). */
export function RecognitionCard() {
  const t = useT();
  return (
    <MatchingSwitchCard id="recognition"
      load={async () => { const r = await matching.recognition(); return { enabled: r.enabled, on: r.recognised !== false }; }}
      save={matching.setRecognition}
      words={{
        title: t("recog.title"), label: t("recog.label"), hint: t("recog.hint"),
        savedOn: t("recog.savedOn"), savedOff: t("recog.savedOff"), failed: t("recog.failed"),
        loadFailed: t("recog.loadFailed"),
      }}>
      <p className="small muted">{t("recog.off")}</p>
      <p className="small muted">{t("recog.limits")}</p>
    </MatchingSwitchCard>
  );
}
