"use client";
import { useState } from "react";
import { paperrooms, type Translation } from "@/lib/api/paperrooms";
import { useFeatureOff } from "@/lib/useFeatures";
import { AiLabel } from "@/components/ui";
import { Said } from "./parts";
import { useAct } from "./useAct";

/** Translate a passage. The original stays on screen: a machine translation can be wrong. */
export function Translate({ suggestion = "" }: { suggestion?: string }) {
  const act = useAct();
  const [out, setOut] = useState<Translation | null>(null);
  const noAi = useFeatureOff("agents");
  if (noAi) return null;
  return (
    <details>
      <summary>Translate a passage</summary>
      <form className="stack pr-pad" aria-label="Translate a passage" onSubmit={(e) => {
        e.preventDefault();
        const fd = new FormData(e.currentTarget);
        setOut(null);
        void act.run(async () => setOut(await paperrooms.translate(String(fd.get("text")).trim(), String(fd.get("lang")).trim())));
      }}>
        <div className="field"><label htmlFor="tr-text">Text</label><textarea id="tr-text" name="text" rows={4} maxLength={5000} required defaultValue={suggestion.slice(0, 5000)} /></div>
        <div className="field"><label htmlFor="tr-lang">Into</label><input id="tr-lang" name="lang" required minLength={2} maxLength={40} placeholder="French" /></div>
        <div><button className="btn btn-sm" disabled={act.busy}>{act.busy ? "Translating…" : "Translate"}</button></div>
        <Said err={act.err} />
        {out && (out.translation
          ? <div className="pr-ai" role="status"><p className="row"><AiLabel /> <span className="small muted">Translated by AI. Check it against the original.</span></p><p className="pr-text">{out.translation}</p></div>
          : <p role="status" className="muted">Translation is not available right now.</p>)}
      </form>
    </details>
  );
}
