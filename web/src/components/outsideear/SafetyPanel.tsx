"use client";
import Link from "next/link";
import type { EarResources } from "@/lib/api/outsideear";
import { Glyph } from "@/components/Glyph";

/** Emergency text first, always. With `full`, also what this is, what Agora checked and could not check, and who will
 * read the question: shown before anyone can write one. */
export function SafetyPanel({ crisis, framing, full }: { crisis: string; framing: string; full?: EarResources }) {
  return (
    <section className="card stack oe-safe" aria-label="Before you start">
      <h2><Glyph k="caution" /> {full ? "Read this first" : "If you are not safe"}</h2>
      <p className="oe-crisis">{crisis}</p>
      <p className="small">{framing}</p>
      {full && (
        <>
          <details>
            <summary>Who will read your question</summary>
            <ul className="oe-list small">
              <li>Up to {full.readers_at_once} advisers at a time, and {full.readers_max} at most, read exactly what you write before one of them answers. They see no name, not even a pen name.</li>
              <li>It reaches them after a random delay, so the time says nothing about you.</li>
              <li>If nobody has answered after {full.search_days} days we stop looking.</li>
              <li>When an adviser answers you talk under a name made up for this one conversation. It ends after {full.conversation_days} days. The text is erased within {full.erased_after_days} days of closing.</li>
              <li>Agora stores the text encrypted, but Agora runs the server and holds the key. This is not end-to-end encrypted.</li>
              <li>Staff see messages only if one of you reports the other and attaches them. Who you are stays hidden from them unless an administrator opens it for a serious reason, which is recorded.</li>
            </ul>
          </details>
          <details>
            <summary>What &ldquo;no ties&rdquo; means, and what we cannot see</summary>
            <p className="small"><strong>We check:</strong></p>
            <ul className="oe-list small">{full.checked.map((x) => <li key={x}>{x}</li>)}</ul>
            <p className="small" style={{ marginTop: 8 }}><strong>We cannot see:</strong></p>
            <ul className="oe-list small">{full.not_checked.map((x) => <li key={x}>{x}</li>)}</ul>
          </details>
          <details>
            <summary>Protect yourself on this device</summary>
            <ul className="oe-list small">
              <li>Do not use a work or shared computer if someone else may look at it. Your browser history will show this page.</li>
              <li>What you type is not saved until you send it. If you leave the page, it is gone.</li>
              <li>Notifications only say &ldquo;You have a private update&rdquo;.</li>
              <li><Link href="/home" replace>Leave this page now</Link></li>
            </ul>
          </details>
        </>
      )}
    </section>
  );
}
