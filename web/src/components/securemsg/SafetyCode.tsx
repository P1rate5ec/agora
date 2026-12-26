"use client";
import { useMemo, useState } from "react";
import { canReadQr, photoMatches, safetyQr } from "@/lib/securemsg/qr";
import { Glyph } from "@/components/Glyph";

/** The safety number as a code, for two people in the same room. It says exactly what the digits say. */
export function SafetyCode({ value }: { value: string }) {
  const [result, setResult] = useState<string | null>(null);
  const path = useMemo(() => safetyQr(value).flatMap((row, y) => row.flatMap((on, x) => (on ? [`M${x + 4} ${y + 4}h1v1h-1z`] : []))).join(""), [value]);
  const reads = canReadQr();
  async function check(photo: File | undefined) {
    if (!photo) return;
    setResult("Looking at the photo…");
    const same = await photoMatches(photo, value).catch(() => null);
    setResult(same === null ? "No safety code was found in that photo. Try again closer up, or compare the digits."
      : same ? "Same number. If you took this photo from their screen yourself, you can go on." : "This is a different number. Do not go on: someone may be reading along, or this is not the code for the two of you.");
  }
  return (
    <details className="sm-code">
      <summary className="small">Show as a code</summary>
      <div className="stack">
        <svg viewBox="0 0 37 37" role="img" aria-label="The same safety number as a QR code" shapeRendering="crispEdges"><rect width="37" height="37" fill="#fff" /><path d={path} fill="#000" /></svg>
        <p className="small muted">When you are together: any camera app shows the 60 digits in the other person&rsquo;s code. They must be the digits above. A code sent to you in a message proves nothing.</p>
        {reads && (
          <div className="field"><label htmlFor="sm-photo"><Glyph k="trust" size="sm" /> Compare with a photo of their screen</label>
            <input id="sm-photo" type="file" accept="image/*" capture="environment" onChange={(e) => { void check(e.target.files?.[0]); e.target.value = ""; }} />
            <span className="hint">The photo stays in this browser.</span></div>
        )}
        {result && <p className="small" role="status">{result}</p>}
      </div>
    </details>
  );
}
