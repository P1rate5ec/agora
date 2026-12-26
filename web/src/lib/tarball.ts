// Packs files somebody chose into one .tar.gz in the browser, so nobody has to know what that is. The same files always
// give the same bytes (names sorted, no dates, no owner), so the fingerprint can be checked again later.

export interface PackFile { path: string; data: Uint8Array }
const SAFE = /^[A-Za-z0-9._-]{1,100}$/;

/** Why these names cannot be packed, in words for the person, or null. */
export function packProblem(files: { path: string }[], max = 300): string | null {
  if (!files.length) return "Choose at least one file.";
  if (files.length > max) return `Choose at most ${max} files.`;
  const seen = new Set<string>();
  for (const { path } of files) {
    if (!path.split("/").every((p) => SAFE.test(p) && p !== "." && p !== "..")) return `Rename "${path}": use letters, digits, dots, dashes and underscores, without spaces.`;
    if (new TextEncoder().encode(path).length > 100) return `The path "${path}" is too long.`;
    if (seen.has(path.toLowerCase())) return `Two files are both called "${path}".`;
    seen.add(path.toLowerCase());
  }
  return null;
}

/** Paths as chosen: a folder keeps its inner structure (without the folder's own name); hidden files are left out. */
export function pathsOf(files: File[]): { path: string; file: File }[] {
  const all = files.map((file) => ({ file, path: file.webkitRelativePath || file.name }));
  const inFolder = all.every((f) => f.path.includes("/"));
  return all.map((f) => ({ ...f, path: inFolder ? f.path.split("/").slice(1).join("/") : f.path }))
    .filter((f) => !f.path.split("/").some((p) => p.startsWith(".") || p === "__pycache__" || p === "__MACOSX"));
}

function header(path: string, size: number): Uint8Array {
  const h = new Uint8Array(512);
  const put = (s: string, at: number) => h.set(new TextEncoder().encode(s), at);
  const octal = (n: number, width: number) => `${n.toString(8).padStart(width - 1, "0")}\0`;
  put(path, 0);
  put(octal(0o644, 8), 100);
  put(octal(0, 8), 108);
  put(octal(0, 8), 116);
  put(octal(size, 12), 124);
  put(octal(0, 12), 136);
  put("        ", 148);
  put("0", 156);
  put("ustar\0", 257);
  put("00", 263);
  const sum = h.reduce((a, b) => a + b, 0);
  put(`${sum.toString(8).padStart(6, "0")}\0 `, 148);
  return h;
}

export function tar(files: PackFile[]): Uint8Array {
  const sorted = [...files].sort((a, b) => (a.path < b.path ? -1 : 1));
  const total = sorted.reduce((n, f) => n + 512 + Math.ceil(f.data.length / 512) * 512, 1024);
  const out = new Uint8Array(total);
  let at = 0;
  for (const f of sorted) {
    out.set(header(f.path, f.data.length), at);
    out.set(f.data, at + 512);
    at += 512 + Math.ceil(f.data.length / 512) * 512;
  }
  return out;
}

function crc32(data: Uint8Array): number {
  let c = ~0;
  for (const b of data) {
    c ^= b;
    for (let k = 0; k < 8; k++) c = c & 1 ? (c >>> 1) ^ 0xedb88320 : c >>> 1;
  }
  return ~c >>> 0;
}

/** gzip without compression, for browsers that have no CompressionStream. */
export function gzipStored(data: Uint8Array): Uint8Array {
  const blocks = Math.max(1, Math.ceil(data.length / 65535));
  const out = new Uint8Array(10 + data.length + blocks * 5 + 8);
  const view = new DataView(out.buffer);
  out.set([0x1f, 0x8b, 8, 0, 0, 0, 0, 0, 0, 255]);
  let at = 10;
  for (let i = 0; i < blocks; i++) {
    const part = data.subarray(i * 65535, (i + 1) * 65535);
    out[at] = i === blocks - 1 ? 1 : 0;
    view.setUint16(at + 1, part.length, true);
    view.setUint16(at + 3, ~part.length & 0xffff, true);
    out.set(part, at + 5);
    at += 5 + part.length;
  }
  view.setUint32(at, crc32(data), true);
  view.setUint32(at + 4, data.length, true);
  return out;
}

const STORE_BELOW = 500_000;
const asBlob = (b: Uint8Array) => new Blob([b as Uint8Array<ArrayBuffer>], { type: "application/gzip" });

export async function pack(files: PackFile[]): Promise<Blob> {
  const plain = tar(files);
  // Small packs are stored, not squeezed: then every browser makes the very same bytes from the same files.
  if (plain.length <= STORE_BELOW || typeof CompressionStream === "undefined") return asBlob(gzipStored(plain));
  try {
    const zipped = new Response(new Blob([plain as Uint8Array<ArrayBuffer>]).stream().pipeThrough(new CompressionStream("gzip")));
    return asBlob(new Uint8Array(await zipped.arrayBuffer()));
  } catch {
    return asBlob(gzipStored(plain));
  }
}

export async function bytesOf(file: Blob): Promise<Uint8Array> {
  return new Uint8Array(typeof file.arrayBuffer === "function" ? await file.arrayBuffer() : await new Response(file).arrayBuffer());
}

/** A table as CSV. Text that a spreadsheet would run as a formula gets a leading apostrophe. */
export function toCsv(columns: string[], rows: (string | number | boolean | null)[][]): string {
  const cell = (v: string | number | boolean | null) => {
    if (v === null) return "";
    if (typeof v !== "string") return String(v);
    const safe = /^[=+\-@\t\r]/.test(v) ? `'${v}` : v;
    return /[",\n\r]/.test(safe) ? `"${safe.replaceAll('"', '""')}"` : safe;
  };
  return [columns, ...rows].map((r) => r.map(cell).join(",")).join("\r\n") + "\r\n";
}
