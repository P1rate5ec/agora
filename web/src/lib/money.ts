/** Exact money text for the payments screens. Amounts are whole minor units (cents, satoshis); no floats anywhere. */
const EXPONENTS: Record<string, number> = { JPY: 0, SATS: 0, BTC: 8 };
export const exponentOf = (currency: string): number => EXPONENTS[currency.toUpperCase()] ?? 2;

function group(whole: string): string {
  return whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}
/** "12.50" / "1,250.00" / "−3.00" (a real minus sign). */
export function plainAmount(minor: number, currency: string): string {
  const exp = exponentOf(currency);
  const digits = String(Math.abs(Math.trunc(minor))).padStart(exp + 1, "0");
  const whole = group(digits.slice(0, digits.length - exp));
  return `${minor < 0 ? "\u2212" : ""}${whole}${exp ? `.${digits.slice(-exp)}` : ""}`;
}
/** "12.50 CAD": the code, not a symbol, because "$" alone does not say which dollar. */
export function moneyText(minor: number, currency: string): string {
  return `${plainAmount(minor, currency)}\u00a0${currency}`;
}
/** "+12.50 CAD" / "−3.00 CAD" for statement lines. */
export function signedMoney(minor: number, currency: string): string {
  return `${minor > 0 ? "+" : ""}${moneyText(minor, currency)}`;
}
/** What a person typed ("25", "25.5", "1,250.00", French "25,50") as minor units, or null when it is not an exact amount. */
export function parseAmount(text: string, currency: string): number | null {
  const exp = exponentOf(currency);
  let t = text.trim().replace(/[\s\u00a0\u202f]/g, "");
  if (/^\d+,\d{1,2}$/.test(t) && exp === 2) t = t.replace(",", ".");
  else if (/^\d{1,3}(,\d{3})+(\.\d+)?$/.test(t)) t = t.replace(/,/g, "");
  const m = /^(\d{1,12})(?:\.(\d*))?$/.exec(t);
  if (!m || (m[2] ?? "").length > exp) return null;
  const n = Number(m[1]! + (m[2] ?? "").padEnd(exp, "0"));
  return Number.isSafeInteger(n) ? n : null;
}
/** Split `total` by weights exactly like the server (largest remainder, then order), so what a form shows adds up. */
export function allocate(total: number, weights: number[]): number[] {
  const sum = weights.reduce((a, b) => a + b, 0);
  if (sum <= 0) return weights.map(() => 0);
  const big = weights.map((w) => BigInt(total) * BigInt(w));
  const base = big.map((x) => Number(x / BigInt(sum)));
  const rem = big.map((x) => Number(x % BigInt(sum)));
  let left = total - base.reduce((a, b) => a + b, 0);
  for (const i of weights.map((_, k) => k).sort((a, b) => rem[b]! - rem[a]! || a - b)) {
    if (left <= 0) break;
    base[i]! += 1;
    left -= 1;
  }
  return base;
}
