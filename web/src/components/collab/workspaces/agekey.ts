// age keys in the format the `age` program reads: "age1..." (public) and "AGE-SECRET-KEY-1..." (private, bech32 of the
// raw 32 bytes). Made in this browser; the private half is never sent anywhere.
const ALPHABET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l";
const GEN = [0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3];

function polymod(values: number[]): number {
  let chk = 1;
  for (const v of values) {
    const top = chk >>> 25;
    chk = ((chk & 0x1ffffff) << 5) ^ v;
    for (let i = 0; i < 5; i++) if ((top >>> i) & 1) chk ^= GEN[i]!;
  }
  return chk;
}

export function bech32(hrp: string, bytes: Uint8Array): string {
  const data: number[] = [];
  let acc = 0, bits = 0;
  for (const b of bytes) {
    acc = (acc << 8) | b;
    bits += 8;
    while (bits >= 5) { bits -= 5; data.push((acc >>> bits) & 31); }
    acc &= (1 << bits) - 1;
  }
  if (bits) data.push((acc << (5 - bits)) & 31);
  const chars = [...hrp].map((c) => c.charCodeAt(0));
  const mod = polymod([...chars.map((c) => c >>> 5), 0, ...chars.map((c) => c & 31), ...data, 0, 0, 0, 0, 0, 0]) ^ 1;
  const check = [0, 1, 2, 3, 4, 5].map((i) => (mod >>> (5 * (5 - i))) & 31);
  return `${hrp}1${[...data, ...check].map((d) => ALPHABET[d]).join("")}`;
}

export interface AgeKey { publicKey: string; privateKey: string }

export async function newAgeKey(): Promise<AgeKey> {
  const pair = (await crypto.subtle.generateKey({ name: "X25519" }, true, ["deriveBits"])) as CryptoKeyPair;
  const pub = new Uint8Array(await crypto.subtle.exportKey("raw", pair.publicKey));
  const pkcs8 = new Uint8Array(await crypto.subtle.exportKey("pkcs8", pair.privateKey));
  return { publicKey: bech32("age", pub), privateKey: bech32("age-secret-key-", pkcs8.slice(-32)).toUpperCase() };
}

/** What a member may paste as a public key: an age1... key without typing mistakes, or 32 bytes in base64. */
export function looksLikePublicKey(v: string): boolean {
  const key = v.trim();
  if (/^[A-Za-z0-9+/]{43}=$/.test(key)) return true;
  if (!/^age1[qpzry9x8gf2tvdw0s3jn54khce6mua7l]{58}$/.test(key)) return false;
  return polymod([3, 3, 3, 0, 1, 7, 5, ...[...key.slice(4)].map((c) => ALPHABET.indexOf(c))]) === 1;  // 3,3,3,0,1,7,5: "age"
}
