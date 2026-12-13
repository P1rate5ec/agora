/** The light part of the protocol: the error type and base64 helpers. Kept apart from protocol.ts so screens that
 * only read or write the sealed local blob (device setup, before any crypto runs) do not load the crypto libraries. */
export class E2EError extends Error {}

type Bytes = Uint8Array<ArrayBuffer>;

export function b64e(b: Uint8Array): string {
  let s = "";
  for (const x of b) s += String.fromCharCode(x);
  return btoa(s);
}
export function b64d(s: string): Bytes {
  if (typeof s !== "string" || !/^[A-Za-z0-9+/]*={0,2}$/.test(s) || s.length % 4 !== 0) throw new E2EError("bad base64");
  const bin = atob(s);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}
