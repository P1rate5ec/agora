/** File fingerprints (SHA-256), computed in the browser. Big files are read in pieces so a phone does not run out of memory. */
import { sha256 } from "@noble/hashes/sha2.js";
import { bytesToHex } from "@noble/hashes/utils.js";
import { sha256Hex } from "@/lib/browserCrypto";

const WHOLE = 32 * 1024 * 1024;

export async function fingerprintFile(file: Blob, onProgress?: (share: number) => void): Promise<string> {
  if (file.size <= WHOLE || typeof file.stream !== "function") return sha256Hex(file);
  const h = sha256.create();
  const reader = file.stream().getReader();
  let done = 0;
  for (;;) {
    const part = await reader.read();
    if (part.done) return bytesToHex(h.digest());
    h.update(part.value);
    done += part.value.length;
    onProgress?.(done / file.size);
  }
}

export function sizeLabel(bytes: number): string {
  if (bytes < 1000) return `${bytes} bytes`;
  const units = ["kB", "MB", "GB", "TB"];
  let n = bytes / 1000, i = 0;
  while (n >= 1000 && i < units.length - 1) { n /= 1000; i++; }
  return `${n < 10 ? n.toFixed(1) : Math.round(n)} ${units[i]}`;
}
