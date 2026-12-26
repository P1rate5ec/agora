/** The browser's copy of services/agora/modules/nearmiss/patterns.py: patterns from other teams, so no regular
 * expressions. `*` is any run of characters in a line, `?` any one character, `#` any one digit, and a backslash makes
 * the next sign ordinary. One fixed step per character of the text, so no pattern can make the page hang. */
const ANY = 0, DIGIT = 1;

function parse(pattern: string): { signs: (string | number)[]; runs: Set<number> } {
  const signs: (string | number)[] = [];
  const runs = new Set<number>();
  const chars = [...pattern.toLowerCase()];
  for (let i = 0; i < chars.length; i++) {
    const ch = chars[i]!;
    if (ch === "*") runs.add(signs.length);
    else if (ch === "\\") signs.push(chars[++i] ?? "\\");
    else signs.push(ch === "?" ? ANY : ch === "#" ? DIGIT : ch);
  }
  return { signs, runs };
}

/** At least three ordinary characters: a pattern of only wildcards would fail every answer. The server checks the same. */
export function isUsable(pattern: string): boolean {
  const { signs } = parse(pattern);
  return !signs.includes("\n") && signs.filter((s) => typeof s === "string" && s.trim() !== "").length >= 3;
}

export function matches(pattern: string, text: string): boolean {
  const { signs, runs } = parse(pattern);
  if (!signs.length) return false;
  // bit i = "the first i+1 signs match a stretch of the line ending here"
  const one = BigInt(1);
  const zero = BigInt(0);
  const bit = (i: number) => one << BigInt(i);
  let anywhere = zero, digit = zero, stay = zero;
  const exact = new Map<string, bigint>();
  signs.forEach((s, i) => {
    if (s === ANY) anywhere |= bit(i);
    if (s === ANY || s === DIGIT) digit |= bit(i);
    if (typeof s === "string") exact.set(s, (exact.get(s) ?? zero) | bit(i));
    if (i > 0 && runs.has(i)) stay |= bit(i - 1);
  });
  const done = bit(signs.length - 1);
  let state = zero;
  for (const ch of text.toLowerCase()) {
    if (ch === "\n") { state = zero; continue; }
    const fits = (ch >= "0" && ch <= "9" ? digit : anywhere) | (exact.get(ch) ?? zero);
    state = (((state << one) | one) & fits) | (state & stay);
    if (state & done) return true;
  }
  return false;
}
