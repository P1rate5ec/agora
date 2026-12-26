"use client";
import type { ReactNode } from "react";

export type StateTone = "turn" | "good" | "bad" | "warn" | "quiet";

const GOOD = new Set(["accepted", "approved", "confirmed", "signed", "done", "completed", "complete", "resolved", "settled", "anchored", "active", "passed", "paid",
  "released", "delivered", "verified", "sealed", "published", "worked", "replicated", "open_now"]);
const BAD = new Set(["declined", "rejected", "failed", "disputed", "revoked", "refused", "dead", "error", "flagged", "did_not_work"]);
/** Words that say the reader has to act. They win over the status: "Waiting for you" is never grey. */
const YOURS = /^(your turn|waiting for you\b|needs? your|you need to|waiting for your)/i;

/** The tone of a status chip, from the status word the API sends and the words on the chip. */
export function toneOf(status: string, label = ""): StateTone {
  if (YOURS.test(label)) return "turn";
  const s = status.toLowerCase();
  return GOOD.has(s) ? "good" : BAD.has(s) ? "bad" : "quiet";
}

/** A state in a chip. The same tones everywhere: `turn` waits for the reader (purple), `good` is settled (green),
 * `bad` went wrong (red), `warn` needs a careful look (orange), `quiet` is everything else, including waiting for somebody else. The words carry the meaning. */
export function StateTag({ tone = "quiet", children }: { tone?: StateTone; children: ReactNode }) {
  return <span className={`tag state-tag state-${tone}`}>{children}</span>;
}

/** "Your turn", in the same words and colour on every list and page. */
export function YourTurn({ children = "Your turn" }: { children?: ReactNode }) {
  return <StateTag tone="turn">{children}</StateTag>;
}

/** "What happens now": who has to act, and the one thing to do about it. One per detail page, at the top.
 * `tone`: `turn` when it waits for the reader, `good` when it is settled, `wait` otherwise. */
export function NowBox({ title, tone = "wait", label = "What happens now", as: H = "h2", children }: {
  title: ReactNode; tone?: "turn" | "wait" | "good"; label?: string; as?: "h2" | "h3"; children?: ReactNode;
}) {
  return (
    <section className="now-box" data-tone={tone} aria-label={label}>
      <H className="now-title">{title}</H>
      {children}
    </section>
  );
}
