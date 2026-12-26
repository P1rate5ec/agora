/** The same steps as services/agora/modules/anomaly/normalise.py, for entries that are prepared in the browser
 * ("scrambled words only"). Both sides are tested against services/tests/anomaly/fixtures/signatures.json: change them
 * together. The word lists come from the server (GET /v1/anomaly/vocabulary). */

export type Vocabulary = {
  version: number;
  stop: string[]; generic: string[]; negation: string[];
  up: string[]; down: string[]; speed: string[]; flat_words: string[];
  sizes: Record<string, number>; fractions: Record<string, number>; numbers: Record<string, number>;
  fixed_conditions: [string, string, number][];
  units: Record<string, Record<string, [number, number]>>;
  names: string[]; attached_ok: string[];
  inverse: string[][]; synonyms: string[][];
};

// Python's \w and \b know every alphabet; JavaScript's do not.
const START = "(?<![\\p{L}\\p{N}_])";
const END = "(?![\\p{L}\\p{N}_])";
const re = (body: string, flags = "gu") => new RegExp(body, flags);

const BREAK = "|";
const GREEK: [string, string][] = [["α", "alpha"], ["β", "beta"], ["γ", "gamma"], ["δ", "delta"], ["λ", "lambda"], ["μ", "u"], ["ω", "omega"],
  ["σ", "sigma"], ["θ", "theta"]];
const PREFIX: Record<string, string> = { p: "pico", n: "nano", u: "micro", "\u00b5": "micro", "\u03bc": "micro", m: "milli", "": "" };
const MOLAR = re(`([0-9] ?)([pnu\u00b5\u03bcm]?)M${END}`);
const ISE = re(`([a-z]{3})is(e|ed|es|ing|ation|er|ers)${END}`);
const NUM_DASH = re("([0-9])-([a-z])");
const VOWEL = /[aeiouy]/;
const DIGITS = /^[0-9]+$/;

/** Lower case, plain letters, one kind of dash, no apostrophes. */
export function fold(text: string | null | undefined): string {
  let t = (text ?? "").replace(MOLAR, (_m, a: string, b: string) => `${a} ${PREFIX[b]}molar`);
  t = t.normalize("NFKD").toLowerCase().replace(/[\u0300-\u036f]/g, "");
  for (const [a, b] of GREEK) t = t.replaceAll(a, b);
  t = t.replace(/[\u2010-\u2015\u2212]/g, "-").replaceAll("\u2019", "'").replaceAll("n't", " not").replaceAll("'", "");
  t = t.replace(/[°º~≈]/g, " ").replaceAll("×", "x");
  t = t.replace(re(`([0-9]),([0-9]{3})${END}`), "$1$2").replace(re(`${START}minus ([0-9])`), "-$1").replace(ISE, "$1iz$2");
  return t.replaceAll("\n", " ; ").replace(/\s+/g, " ").trim();
}

const ENDINGS: [string, number][] = [["escence", 3], ["escent", 3], ["ation", 4], ["ment", 4], ["iency", 4], ["ient", 4], ["ance", 5],
  ["ence", 5], ["ant", 5], ["ent", 5], ["ion", 5], ["or", 5], ["er", 5], ["ate", 4], ["at", 4]];

/** A small suffix cutter: "increased", "increases" and "increase" become one word. */
export function stem(word: string): string {
  let w = word;
  if (w.length <= 3 || !/^[a-z]+$/.test(w)) return w;
  if (w.endsWith("ies") && w.length > 4) w = `${w.slice(0, -3)}y`;
  else if (/(sses|shes|ches|xes|zes)$/.test(w)) w = w.slice(0, -2);
  else if (w.endsWith("s") && !/(ss|us|is)$/.test(w)) w = w.slice(0, -1);
  for (const suf of ["ing", "ed"]) {
    let rest = w.slice(0, -suf.length);
    if (!w.endsWith(suf) || rest.length < 3 || !VOWEL.test(rest)) continue;
    const last = rest.at(-1)!;
    if (rest.length >= 4 && last === rest.at(-2) && !"lsz".includes(last)) rest = rest.slice(0, -1);
    else if (/^[^aeiou][aeiou][^aeiouwxy]$/.test(rest)) rest += "e";
    w = rest;
    break;
  }
  if (w.endsWith("ly") && w.length >= 6) w = w.slice(0, -2);
  for (const [suf, least] of ENDINGS) {
    if (w.endsWith(suf) && w.length - suf.length >= least) {
      w = w.slice(0, -suf.length);
      break;
    }
  }
  return w.length >= 5 && w.endsWith("e") ? w.slice(0, -1) : w;
}

const GLUED = re(`${START}([a-z]+)-([0-9]+[a-z]*)${END}`);
const INITIAL = re(`${START}([a-z])\\.`);

function rawTokens(text: string): string[] {
  const t = text.replace(GLUED, "$1$2").replace(INITIAL, "$1").replace(NUM_DASH, "$1 $2").replace(/([0-9])\.([0-9])/g, "$1_$2");
  const parts = t.replace(/[,;:.!?()\n]/g, " | ").replaceAll("_", "").match(/[\p{L}\p{N}]+|\|/gu);
  return (parts ?? []).map(stem);
}

export type Meaning = { words: string[]; points: -1 | 0 | 1 };
export type Numbers = Record<string, number[]>;

export class Normaliser {
  private readonly sets: Record<"stop" | "generic" | "negation" | "up" | "down" | "speed" | "flat", Set<string>>;
  private readonly phrases = new Map<string, string>();
  private readonly longest: number;
  private readonly units = new Map<string, [string, number, number]>();
  private readonly unitPattern: RegExp;

  constructor(readonly vocab: Vocabulary) {
    const key = (p: string) => rawTokens(fold(p));
    for (const row of vocab.synonyms) {
      for (const p of row) {
        const k = key(p).join(" ");
        if (!this.phrases.has(k)) this.phrases.set(k, row[0]!);
      }
    }
    const marked = (list: string[]) => new Set(list.map((p) => {
      const k = key(p);
      const canon = k.join("");
      if (k.length > 1 && !this.phrases.has(k.join(" "))) this.phrases.set(k.join(" "), canon);
      return canon;
    }));
    const one = (list: string[]) => new Set(list.map(stem));
    const v = vocab;
    this.sets = { up: marked(v.up), down: marked(v.down), speed: marked(v.speed), flat: marked(v.flat_words),
      stop: one([...v.stop, ...Object.keys(v.sizes), ...Object.keys(v.fractions), ...Object.keys(v.numbers)]),
      generic: one(v.generic), negation: one(v.negation) };
    this.longest = Math.max(...[...this.phrases.keys()].map((k) => k.split(" ").length));
    for (const [dim, units] of Object.entries(v.units)) {
      for (const [u, [factor, offset]] of Object.entries(units)) if (!this.units.has(u)) this.units.set(u, [dim, factor, offset]);
    }
    const names = [...this.units.keys()].sort((a, b) => b.length - a.length).map((u) => u.replace(/[.*+?^${}()|[\]\\/]/g, "\\$&")).join("|");
    this.unitPattern = re(`(^|[^\\p{L}\\p{N}_.\\-])([+\\-]?[0-9]+(?:\\.[0-9]+)?(?:e[+\\-]?[0-9]+)?)( ?)(${names})(?![\\p{L}\\p{N}_/])`);
  }

  /** Known phrases joined to one name, in order, with clause breaks and stop words still in place. */
  words(folded: string): string[] {
    const toks = rawTokens(folded);
    const out: string[] = [];
    for (let i = 0; i < toks.length;) {
      let n = Math.min(this.longest, toks.length - i);
      let name: string | undefined;
      for (; n > 0; n--) if ((name = this.phrases.get(toks.slice(i, i + n).join(" ")))) break;
      out.push(name ?? toks[i]!);
      i += name ? n : 1;
    }
    return out;
  }

  /** Content words and which way the text points. A word after "not" is kept as "not_word". */
  meaning(folded: string, modelNumbers = false): Meaning {
    const s = this.sets;
    const out = new Set<string>();
    let ups = 0;
    let downs = 0;
    let reach = 0;
    for (const t of this.words(folded)) {
      if (t === BREAK) reach = 0;
      else if (s.negation.has(t)) reach = 2;
      else if (s.up.has(t) || s.down.has(t)) {
        if (reach) reach -= 1;
        else if (s.up.has(t)) ups += 1;
        else downs += 1;
      } else if (s.flat.has(t)) continue;
      else if (DIGITS.test(t) && t.length > 1 && modelNumbers) out.add(`no${t}`);
      else if (s.generic.has(t) || s.stop.has(t) || s.speed.has(t) || [...t].length < 2 || DIGITS.test(t)) continue;
      else {
        out.add(reach ? `not_${t}` : t);
        reach = Math.max(0, reach - 1);
      }
    }
    return { words: [...out], points: ups && !downs ? 1 : downs && !ups ? -1 : 0 };
  }

  /** Values by dimension, in one base unit, and the text without them. */
  numbers(folded: string): { found: Numbers; rest: string } {
    const found: Numbers = {};
    const add = (dim: string, value: number) => void (found[dim] ??= []).push(value);
    let text = folded.replace(NUM_DASH, "$1 $2");
    for (const [phrase, dim, value] of this.vocab.fixed_conditions) {
      if (!text.includes(phrase)) continue;
      add(dim, value);
      text = text.replaceAll(phrase, " ");
    }
    text = text.replace(/([0-9]) ?- ?([0-9])/g, "$1 to $2");
    text = text.replace(re(`${START}ph ?(?:=|of|is|was)? ?([0-9]+(?:\\.[0-9]+)?)`), (_m, n: string) => { add("ph", Number(n)); return " "; });
    text = text.replace(this.unitPattern, (m, before: string, num: string, gap: string, unit: string) => {
      if (!gap && unit.length === 1 && !this.vocab.attached_ok.includes(unit)) return m;
      const [dim, factor, offset] = this.units.get(unit)!;
      add(dim, Number(num) * factor + offset);
      return `${before} `;
    });
    return { found, rest: text.replace(/\s+/g, " ").trim() };
  }
}
