import type { Block } from "@/content/help/types";
import type { LegalDoc } from "@/content/legal/types";

/** M56: members never see the lawyer's "[TBD by lawyer: ...]" placeholders. The full list stays in
 * src/content/legal/*.ts (and docs/NEEDS_HUMAN.md) for the lawyer; the page shows one calm notice instead.
 * A placeholder that follows a finished sentence, or qualifies a word ("Ontario [TBD: confirm province]"), is simply
 * left out. One that stands for a missing value ("... at [TBD: email].", "are: [TBD: list].") makes its sentence
 * unfinished, so that sentence is left out. */
const TBD = /\s*\[TBD[^\]]*\]/g;
const NEEDS_VALUE = /(?::|\b(?:and|at|or|are|is|to|of))\s*$/i;

function sentenceBounds(text: string, from: number, to: number): [number, number] {
  let start = 0;
  for (let i = from - 1; i > 0; i--) {
    if (/[.!?]/.test(text[i - 1]!) && /\s/.test(text[i]!)) { start = i; break; }
  }
  let end = text.length;
  const m = /[.!?](\s|$)/.exec(text.slice(to));
  if (m) end = to + m.index + 1;
  return [start, end];
}

export function finalText(text: string): string {
  let out = text;
  for (;;) {
    const m = /\[TBD[^\]]*\]/.exec(out);
    if (!m) break;
    const before = out.slice(0, m.index);
    const orAt = /\s+or at\s*$/.exec(before);  // "write from the contact page or at [TBD: email]": keep the page
    if (orAt) { out = before.slice(0, orAt.index) + out.slice(m.index + m[0].length); continue; }
    if (NEEDS_VALUE.test(before) && !/[.!?]\s*$/.test(before)) {
      const [s, e] = sentenceBounds(out, m.index, m.index + m[0].length);
      out = (out.slice(0, s) + out.slice(e)).replace(/\s{2,}/g, " ");
    } else {
      out = before.replace(/\s+$/, "") + out.slice(m.index + m[0].length);
    }
  }
  return out.replace(TBD, "").replace(/\s+([.,;])/g, "$1").trim();
}

export function hasPlaceholders(doc: LegalDoc): boolean {
  return JSON.stringify(doc).includes("[TBD");
}

/** The blocks as members see them: placeholders out, emptied paragraphs and list items dropped. */
export function finalBlocks(blocks: Block[]): Block[] {
  const out: Block[] = [];
  for (const b of blocks) {
    if (b.kind === "ul" || b.kind === "ol") {
      const items = b.items.map(finalText).filter(Boolean);
      if (items.length) out.push({ ...b, items });
    } else {
      const text = finalText(b.text);
      if (text) out.push({ ...b, text });
    }
  }
  return out;
}
