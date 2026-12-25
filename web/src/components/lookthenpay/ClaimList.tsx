"use client";
import type { ReactNode } from "react";
import { Glyph } from "@/components/Glyph";
import type { Claim } from "@/lib/api/lookthenpay";
import { describeClaim } from "./claims";

/** Claims as sentences. `results`: true passed, false did not pass, null or absent not known. */
export function ClaimList({ claims, results, unknown, action, label = "Claims", words = ["Passed", "Did not pass"] }: {
  claims: Claim[]; results?: Record<string, boolean | null>; unknown?: string; action?: (c: Claim) => ReactNode; label?: string; words?: [string, string];
}) {
  return (
    <ul className="deal-claims" aria-label={label}>
      {claims.map((c) => {
        const r = results?.[c.id];
        return (
          <li key={c.id}>
            <span className="grow">{c.text ?? describeClaim(c)}</span>
            {r === true ? <span className="deal-mark is-pass"><Glyph k="done" size="sm" /> {words[0]}</span>
              : r === false ? <span className="deal-mark is-fail"><Glyph k="caution" size="sm" /> {words[1]}</span>
                : unknown ? <span className="deal-mark muted">{unknown}</span> : null}
            {action?.(c)}
          </li>
        );
      })}
    </ul>
  );
}
