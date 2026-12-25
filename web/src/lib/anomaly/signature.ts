/** What an entry is compared by, made in the browser for "scrambled words only" entries: the same as
 * services/agora/modules/anomaly/signature.py `scrambled(build(entry))`. The sentences stay on this device; the server
 * gets a code for each specific word. A code hides a word from someone reading the database, not from someone who
 * tries a whole dictionary: the form says so. */
import { fold, Normaliser, type Numbers, type Vocabulary } from "./normalise";

export const SIGNATURE_VERSION = 1;
const FACETS = ["system", "method", "quantity", "observed", "conditions", "also"] as const;
type Facet = (typeof FACETS)[number];

/** The fields that are compared, by their API names. */
export type AnomalyFacts = {
  system: string; method: string; quantity: string; other_names: string; conditions: string;
  expected: string; observed: string; magnitude: string; direction: string;
};
export type Size = { ratio?: number; dim?: string; value?: number };
export type Signature = {
  version: number; direction: string; words: Record<Facet, string[]>; names: string[]; agents: string[];
  points: number; turned: string; size: Size; numbers: Numbers;
};

const E = "(?![\\p{L}\\p{N}_])";
const RATIO = new RegExp(`([0-9]+(?:\\.[0-9]+)?) ?(?:x|fold|times|time)${E}`, "u");
const FACTOR = /(?<![\p{L}\p{N}_])factor (?:of )?([0-9]+(?:\.[0-9]+)?)/u;
const PERCENT = /([0-9]+(?:\.[0-9]+)?) ?(?:%|percent|per cent)/;

const fromPercent = (p: number, direction: string) =>
  (direction === "down" && p < 100 ? -Math.log2(1 - p / 100) : Math.log2(1 + p / 100));

function ratio(v: Vocabulary, text: string, direction: string, percent: boolean): number | null {
  const t = text.replace(/([0-9])-([a-z])/g, "$1 $2");
  let m = percent ? PERCENT.exec(t) : null;
  if (m) return fromPercent(Number(m[1]), direction);
  m = RATIO.exec(t) ?? FACTOR.exec(t);
  if (m && Number(m[1]) > 0) return Math.abs(Math.log2(Number(m[1])));
  const toks = t.match(/[a-z]+/g) ?? [];
  const of = (table: Record<string, number>, w: string) => (Object.hasOwn(table, w) ? table[w] : undefined);
  for (const [i, w] of toks.entries()) {
    const next = toks[i + 1] ?? "";
    const size = of(v.sizes, w);
    if (size !== undefined) return Math.log2(size);
    const n = of(v.numbers, w);
    if (n !== undefined && (next === "times" || next === "fold") && n > 1) return Math.log2(n);
    const share = of(v.fractions, w);
    if (share !== undefined && i && ["a", "one"].includes(toks[i - 1]!)) {
      return i > 1 && toks[i - 2] === "to" ? Math.log2(100 / share) : fromPercent(share, direction);
    }
    if (percent && n !== undefined && next === "percent") return fromPercent(n, direction);
  }
  return null;
}

function sizeOf(nz: Normaliser, d: AnomalyFacts): Size {
  const mag = fold(d.magnitude);
  let r = ratio(nz.vocab, mag, d.direction, true);
  if (r === null) {
    for (const [dim, vals] of Object.entries(nz.numbers(mag).found)) {
      if (dim !== "temperature" && vals[0]) return { dim, value: Math.abs(vals[0]) };
    }
    r = ratio(nz.vocab, fold(d.observed), d.direction, false);
  }
  return r ? { ratio: Math.round(r * 1e4) / 1e4 } : {};
}

/** The signature with readable words. `direction` must be one of the form's choices. Exported for the tests. */
export function build(nz: Normaliser, d: AnomalyFacts): Signature {
  const numbers: Numbers = {};
  const words = {} as Record<Facet, string[]>;
  let points = 0;
  for (const facet of FACETS) {
    const { found, rest } = nz.numbers(fold(facet === "also" ? d.other_names : d[facet]));
    if (facet === "system" || facet === "method" || facet === "conditions") {
      for (const [dim, vals] of Object.entries(found)) (numbers[dim] ??= []).push(...vals);
    }
    const m = nz.meaning(rest, facet === "system" || facet === "also");
    words[facet] = m.words;
    if (facet === "observed") points = m.points;
  }
  const name = (p: string) => nz.words(fold(p)).join("");
  const size = sizeOf(nz, d);
  let { direction } = d;
  let turned = "";
  const inverse = new Map(nz.vocab.inverse.map((row) => [name(row[1]!), [name(row[0]!), row[2] ?? "opposite"] as const]));
  const hit = [...words.quantity].sort().find((w) => inverse.has(w));
  if (hit) {
    const [known, how] = inverse.get(hit)!;
    words.quantity = [...new Set(words.quantity.filter((w) => w !== hit).concat(known))];
    turned = how;
    direction = direction === "up" ? "down" : direction === "down" ? "up" : direction;
    points = points ? -points : 0;
  }
  const known = new Set(nz.vocab.names);
  return { version: SIGNATURE_VERSION, direction, words, points, turned, size, numbers,
    names: words.system.filter((w) => known.has(w) || (/[0-9]/.test(w) && /[a-z]/.test(w))),
    agents: words.conditions.filter((w) => known.has(w) || /^[a-z]+[0-9]/.test(w)) };
}

async function sha256(text: string): Promise<string> {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

async function codes(words: string[]): Promise<string[]> {
  return (await Promise.all(words.map(async (w) => (await sha256(`agora-anomaly-${SIGNATURE_VERSION}:${w}`)).slice(0, 20)))).sort();
}

/** Every word replaced by a code. */
export async function scramble(s: Signature): Promise<Signature> {
  const words = Object.fromEntries(await Promise.all(FACETS.map(async (f) => [f, await codes(s.words[f])] as const)));
  return { ...s, words: words as Signature["words"], names: await codes(s.names), agents: await codes(s.agents) };
}

/** The member's own copy of a scrambled entry, and its fingerprint. The random part keeps the fingerprint from being
 * used to test guesses of the text. */
export async function ownCopy(facts: AnomalyFacts & { label: string; free_text: string }, now = new Date()): Promise<{ text: string; sha256: string }> {
  const nonce = [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, "0")).join("");
  const text = JSON.stringify({ kind: "Agora Anomaly Drawer entry", written: now.toISOString(), random: nonce, entry: facts }, null, 2);
  return { text, sha256: await sha256(text) };
}
