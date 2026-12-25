// Web addresses in members' plain text become links. Only http and https, only what parses as an address with no
// user name in it; everything else stays text. Never HTML: React escapes the text and builds the anchor itself.
import { Fragment } from "react";

/** Stops at spaces, quotes, angle brackets, backticks and invisible direction or zero-width characters. */
const URL_RE = /https?:\/\/[^\s<>"'`\u200b-\u200f\u202a-\u202e\u2066-\u2069]+/gi;
const TRAILING = new Set([".", ",", ";", ":", "!", "?", "…", "*", "_", "»", "”", "’"]);
const PAIRS: Record<string, string> = { ")": "(", "]": "[", "}": "{" }; // closing: opening

/** The address without the punctuation of the sentence around it; a bracket stays when the address opened it.
 * One pass to count the brackets and one back from the end, so a very long address costs no more than its length. */
function trim(raw: string): string {
  const spare: Record<string, number> = { ")": 0, "]": 0, "}": 0 }; // closing minus opening, per closing bracket
  for (const c of raw) {
    if (c in PAIRS) spare[c]!++;
    else for (const close in PAIRS) if (PAIRS[close] === c) spare[close]!--;
  }
  let end = raw.length;
  while (end > 0) {
    const c = raw[end - 1]!;
    if (c in PAIRS && spare[c]! > 0) spare[c]!--;
    else if (!TRAILING.has(c)) break;
    end--;
  }
  return raw.slice(0, end);
}

function safeHref(text: string): string | null {
  try {
    const u = new URL(text);
    if ((u.protocol !== "http:" && u.protocol !== "https:") || !u.hostname || u.username || u.password) return null;
    return u.href;
  } catch {
    return null;
  }
}

export function LinkedText({ text }: { text: string }) {
  const out: React.ReactNode[] = [];
  let last = 0;
  for (const m of text.matchAll(URL_RE)) {
    const shown = trim(m[0]);
    const href = safeHref(shown);
    if (!href) continue;
    out.push(<Fragment key={out.length}>{text.slice(last, m.index)}</Fragment>);
    out.push(<a key={out.length} href={href} target="_blank" rel="noopener noreferrer nofollow ugc">{shown}</a>);
    last = m.index + shown.length;
  }
  if (!out.length) return <>{text}</>;
  out.push(<Fragment key={out.length}>{text.slice(last)}</Fragment>);
  return <>{out}</>;
}
