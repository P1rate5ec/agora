/**
 * A QR code for a safety number: exactly 60 digits, so one fixed kind is enough (version 3, 29 x 29, error correction M,
 * numeric, mask 0; ISO/IEC 18004). It holds only the number that is on the screen anyway, no name and no link.
 */
const SIZE = 29;
const DATA = 44;
const EC = 26;

const EXP = new Uint8Array(255);
const LOG = new Uint8Array(256);
for (let i = 0, x = 1; i < 255; i++) {
  EXP[i] = x;
  LOG[x] = i;
  x = x & 0x80 ? ((x << 1) ^ 0x11d) & 0xff : x << 1;
}
const mul = (a: number, b: number) => (a && b ? EXP[(LOG[a]! + LOG[b]!) % 255]! : 0);

function errorCodes(data: Uint8Array): Uint8Array {
  let gen = new Uint8Array([1]);
  for (let i = 0; i < EC; i++) {
    const next = new Uint8Array(gen.length + 1);
    gen.forEach((c, j) => { next[j]! ^= c; next[j + 1]! ^= mul(c, EXP[i]!); });
    gen = next;
  }
  const rest = new Uint8Array(data.length + EC);
  rest.set(data);
  for (let i = 0; i < data.length; i++) {
    const f = rest[i]!;
    if (f) gen.forEach((c, j) => { rest[i + j]! ^= mul(c, f); });
  }
  return rest.slice(data.length);
}

function codewords(digits: string): Uint8Array {
  let bits = "0001" + digits.length.toString(2).padStart(10, "0");
  for (let i = 0; i < digits.length; i += 3) bits += parseInt(digits.slice(i, i + 3), 10).toString(2).padStart(10, "0");
  bits += "0000";
  bits = bits.padEnd(Math.ceil(bits.length / 8) * 8, "0");
  const data = Uint8Array.from({ length: DATA }, (_, i) => (i * 8 < bits.length ? parseInt(bits.slice(i * 8, i * 8 + 8), 2) : (i - bits.length / 8) % 2 ? 0x11 : 0xec));
  const all = new Uint8Array(DATA + EC);
  all.set(data);
  all.set(errorCodes(data), DATA);
  return all;
}

/** Rows of dark (true) and light modules, without the quiet zone (four light modules on every side when drawn). */
export function safetyQr(number: string): boolean[][] {
  const digits = number.replace(/ /g, "");
  if (!/^\d{60}$/.test(digits)) throw new Error("a safety number has 60 digits");
  const m: (boolean | null)[][] = Array.from({ length: SIZE }, () => Array<boolean | null>(SIZE).fill(null));
  const put = (r: number, c: number, on: boolean) => { if (r >= 0 && c >= 0 && r < SIZE && c < SIZE) m[r]![c] = on; };
  for (const [r, c] of [[0, 0], [0, SIZE - 7], [SIZE - 7, 0]] as const) {
    for (let y = -1; y <= 7; y++) for (let x = -1; x <= 7; x++) {
      const ring = Math.max(Math.abs(y - 3), Math.abs(x - 3));
      put(r + y, c + x, ring !== 2 && ring < 4);
    }
  }
  for (let i = 8; i < SIZE - 8; i++) { put(6, i, i % 2 === 0); put(i, 6, i % 2 === 0); }
  for (let y = -2; y <= 2; y++) for (let x = -2; x <= 2; x++) put(22 + y, 22 + x, Math.max(Math.abs(y), Math.abs(x)) !== 1);
  // Format: level M (00), mask 0, with its check bits, XOR 101010000010010. For these values that is the constant itself.
  const format = 0b101010000010010;
  for (let i = 0; i < 15; i++) {
    const on = ((format >> i) & 1) === 1;
    if (i < 6) put(i, 8, on); else if (i < 8) put(i + 1, 8, on); else if (i === 8) put(8, 7, on); else put(8, 14 - i, on);
    if (i < 8) put(8, SIZE - 1 - i, on); else put(SIZE - 15 + i, 8, on);
  }
  put(SIZE - 8, 8, true);
  const words = codewords(digits);
  let n = 0;
  for (let right = SIZE - 1, up = true; right > 0; right -= 2, up = !up) {
    if (right === 6) right--;
    for (let k = 0; k < SIZE; k++) {
      const r = up ? SIZE - 1 - k : k;
      for (const c of [right, right - 1]) {
        if (m[r]![c] !== null) continue;
        const bit = n < words.length * 8 && ((words[n >> 3]! >> (7 - (n & 7))) & 1) === 1;
        m[r]![c] = bit !== ((r + c) % 2 === 0);
        n++;
      }
    }
  }
  return m as boolean[][];
}

interface Detector { detect(image: ImageBitmap): Promise<{ rawValue: string }[]> }
type DetectorClass = new (o: { formats: string[] }) => Detector;
const detector = (): DetectorClass | undefined => (globalThis as { BarcodeDetector?: DetectorClass }).BarcodeDetector;
/** Some browsers can read codes themselves. Where they cannot, the digits are compared by eye. */
export const canReadQr = (): boolean => typeof detector() === "function" && typeof createImageBitmap === "function";

/** Does this photo show the same safety number? null: no code of this kind in it. The photo stays in this browser. */
export async function photoMatches(photo: Blob, number: string): Promise<boolean | null> {
  const D = detector();
  if (!D) return null;
  const image = await createImageBitmap(photo);
  try {
    const found = (await new D({ formats: ["qr_code"] }).detect(image)).map((x) => x.rawValue).filter((x) => /^\d{60}$/.test(x));
    return found.length === 1 ? found[0] === number.replace(/ /g, "") : null;
  } finally {
    image.close();
  }
}
