// A small QR code encoder (ISO/IEC 18004): byte mode, error correction M, versions 1 to 10 (up to 213 bytes). Written
// here so a payment address never has to be sent to a web service or a third-party package to become a picture.

/** Per version (M): codewords per error-correction block, then [blocks, data codewords] groups. */
const BLOCKS: [number, [number, number][]][] = [
  [10, [[1, 16]]], [16, [[1, 28]]], [26, [[1, 44]]], [18, [[2, 32]]], [24, [[2, 43]]],
  [16, [[4, 27]]], [18, [[4, 31]]], [22, [[2, 38], [2, 39]]], [22, [[3, 36], [2, 37]]], [26, [[4, 43], [1, 44]]],
];
const ALIGN = [[], [6, 18], [6, 22], [6, 26], [6, 30], [6, 34], [6, 22, 38], [6, 24, 42], [6, 26, 46], [6, 28, 50]];

const EXP = new Array<number>(512), LOG = new Array<number>(256);
for (let i = 0, x = 1; i < 255; i++) {
  EXP[i] = EXP[i + 255] = x;
  LOG[x] = i;
  x = (x << 1) ^ (x & 0x80 ? 0x11d : 0);
}
const mul = (a: number, b: number) => (a && b ? EXP[LOG[a]! + LOG[b]!]! : 0);

function ecc(data: number[], n: number): number[] {
  let gen = [1];
  for (let i = 0; i < n; i++) gen = [...gen, 0].map((c, j) => c ^ (j ? mul(gen[j - 1]!, EXP[i]!) : 0));
  const rest = [...data, ...new Array<number>(n).fill(0)];
  for (let i = 0; i < data.length; i++) {
    const f = rest[i]!;
    if (f) for (let j = 0; j <= n; j++) rest[i + j]! ^= mul(gen[j]!, f);
  }
  return rest.slice(data.length);
}

function codewords(bytes: Uint8Array, version: number): number[] {
  const [eccLen, groups] = BLOCKS[version - 1]!;
  const total = groups.reduce((s, [n, k]) => s + n * k, 0);
  const bits: number[] = [];
  const put = (v: number, n: number) => { for (let i = n - 1; i >= 0; i--) bits.push((v >> i) & 1); };
  put(4, 4);
  put(bytes.length, version < 10 ? 8 : 16);
  bytes.forEach((b) => put(b, 8));
  put(0, Math.min(4, total * 8 - bits.length));
  while (bits.length % 8) bits.push(0);
  const data: number[] = [];
  for (let i = 0; i < bits.length; i += 8) data.push(parseInt(bits.slice(i, i + 8).join(""), 2));
  for (let pad = 0xec; data.length < total; pad ^= 0xec ^ 0x11) data.push(pad);
  const blocks: number[][] = [];
  let at = 0;
  for (const [n, k] of groups) for (let i = 0; i < n; i++) { blocks.push(data.slice(at, at + k)); at += k; }
  const checks = blocks.map((b) => ecc(b, eccLen));
  const out: number[] = [];
  const longest = Math.max(...blocks.map((b) => b.length));
  for (let i = 0; i < longest; i++) for (const b of blocks) if (i < b.length) out.push(b[i]!);
  for (let i = 0; i < eccLen; i++) for (const c of checks) out.push(c[i]!);
  return out;
}

const MASKS: ((r: number, c: number) => boolean)[] = [
  (r, c) => (r + c) % 2 === 0, (r) => r % 2 === 0, (_r, c) => c % 3 === 0, (r, c) => (r + c) % 3 === 0,
  (r, c) => (Math.floor(r / 2) + Math.floor(c / 3)) % 2 === 0, (r, c) => ((r * c) % 2) + ((r * c) % 3) === 0,
  (r, c) => (((r * c) % 2) + ((r * c) % 3)) % 2 === 0, (r, c) => (((r + c) % 2) + ((r * c) % 3)) % 2 === 0,
];

/** BCH remainder used for the format and version fields. */
function bch(value: number, poly: number, bits: number): number {
  const top = 31 - Math.clz32(poly);
  let v = value << bits;
  while (31 - Math.clz32(v) >= top && v) v ^= poly << (31 - Math.clz32(v) - top);
  return (value << bits) | v;
}

type Grid = (boolean | null)[][];

function frame(version: number): Grid {
  const n = 17 + 4 * version;
  const g: Grid = Array.from({ length: n }, () => new Array<boolean | null>(n).fill(null));
  const finder = (r0: number, c0: number) => {
    for (let r = -1; r <= 7; r++) for (let c = -1; c <= 7; c++) {
      const y = r0 + r, x = c0 + c;
      if (y < 0 || x < 0 || y >= n || x >= n) continue;
      const ring = Math.max(Math.abs(r - 3), Math.abs(c - 3));
      g[y]![x] = ring !== 2 && ring !== 4;
    }
  };
  finder(0, 0); finder(0, n - 7); finder(n - 7, 0);
  const at = ALIGN[version - 1]!;
  for (const r of at) for (const c of at) {
    if (g[r]![c] !== null) continue;
    for (let y = -2; y <= 2; y++) for (let x = -2; x <= 2; x++) g[r + y]![c + x] = Math.max(Math.abs(y), Math.abs(x)) !== 1;
  }
  for (let i = 8; i < n - 8; i++) { g[6]![i] ??= i % 2 === 0; g[i]![6] ??= i % 2 === 0; }
  if (version >= 7) {
    const v = bch(version, 0x1f25, 12);
    for (let i = 0; i < 18; i++) {
      const on = ((v >> i) & 1) === 1, a = Math.floor(i / 3), b = n - 11 + (i % 3);
      g[a]![b] = on; g[b]![a] = on;
    }
  }
  return g;
}

function format(g: Grid, mask: number): void {
  const n = g.length;
  const v = bch(mask, 0x537, 10) ^ 0x5412; // level M is 00
  for (let i = 0; i < 15; i++) {
    const on = ((v >> i) & 1) === 1;
    if (i < 6) g[i]![8] = on; else if (i < 8) g[i + 1]![8] = on; else g[n - 15 + i]![8] = on;
    if (i < 8) g[8]![n - 1 - i] = on; else if (i === 8) g[8]![7] = on; else g[8]![14 - i] = on;
  }
  g[n - 8]![8] = true;
}

function penalty(g: boolean[][]): number {
  const n = g.length;
  let score = 0, dark = 0;
  const lines = [...g, ...g.map((_, c) => g.map((row) => row[c]!))];
  for (const l of lines) {
    for (let i = 0, run = 1; i < n; i++, run++) {
      if (i + 1 < n && l[i + 1] === l[i]) continue;
      if (run >= 5) score += run - 2;
      run = 0;
    }
    const s = l.map((x) => (x ? "1" : "0")).join("");
    for (let i = 0; i + 11 <= n; i++) { const p = s.slice(i, i + 11); if (p === "10111010000" || p === "00001011101") score += 40; }
  }
  for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) {
    if (g[r]![c]) dark++;
    if (r && c && g[r]![c] === g[r - 1]![c] && g[r]![c] === g[r]![c - 1] && g[r]![c] === g[r - 1]![c - 1]) score += 3;
  }
  return score + 10 * Math.floor(Math.abs((dark * 20) / (n * n) - 10));
}

/** The code as rows of dark (true) and light modules, without the quiet zone. Throws when the text is too long. */
export function qrMatrix(text: string): boolean[][] {
  const bytes = new TextEncoder().encode(text);
  const version = BLOCKS.findIndex(([, gs], i) => gs.reduce((s, [n, k]) => s + n * k, 0) * 8 >= 4 + (i < 9 ? 8 : 16) + bytes.length * 8) + 1;
  if (!version) throw new Error("too long for a QR code");
  const words = codewords(bytes, version);
  const base = frame(version);
  const n = base.length;
  format(base, 0); // reserves the format area
  const spots: [number, number][] = [];
  for (let right = n - 1, up = true; right > 0; right -= 2, up = !up) {
    if (right === 6) right--;
    for (let i = 0; i < n; i++) for (const c of [right, right - 1]) { const r = up ? n - 1 - i : i; if (base[r]![c] === null) spots.push([r, c]); }
  }
  let best: boolean[][] = [], low = Infinity;
  MASKS.forEach((mask, k) => {
    const g = base.map((row) => [...row]);
    spots.forEach(([r, c], i) => { g[r]![c] = (((words[i >> 3] ?? 0) >> (7 - (i & 7))) & 1) === 1 !== mask(r, c); });
    format(g, k);
    const s = penalty(g as boolean[][]);
    if (s < low) { low = s; best = g as boolean[][]; }
  });
  return best;
}

/** The dark modules as one SVG path (one unit per module). */
export function qrPath(m: boolean[][]): string {
  return m.map((row, r) => row.map((on, c) => (on ? `M${c} ${r}h1v1h-1z` : "")).join("")).join("");
}
