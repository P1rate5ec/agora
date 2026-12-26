/** Open the encrypted file a buyer downloaded (12-byte nonce, then AES-256-GCM output) and prove that it is the file
 * the claims were checked on. Runs in the browser; the key and the file are sent nowhere. */
export class WrongFile extends Error {}

export async function openPackage(blob: Blob, keyB64: string, sha256: string): Promise<Uint8Array<ArrayBuffer>> {
  const bytes = new Uint8Array(typeof blob.arrayBuffer === "function" ? await blob.arrayBuffer() : await new Response(blob).arrayBuffer());
  let plain: ArrayBuffer;
  try {
    const raw = Uint8Array.from(atob(keyB64), (c) => c.charCodeAt(0));
    const key = await crypto.subtle.importKey("raw", raw, { name: "AES-GCM" }, false, ["decrypt"]);
    plain = await crypto.subtle.decrypt({ name: "AES-GCM", iv: bytes.subarray(0, 12) }, key, bytes.subarray(12));
  } catch {
    throw new WrongFile("The download did not open. It may have been cut off: try again.");
  }
  const got = Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", plain)), (b) => b.toString(16).padStart(2, "0")).join("");
  if (got !== sha256) throw new WrongFile("This is not the file that was checked. Do not use it, and contact support from the Help page.");
  return new Uint8Array(plain);
}
/** A file name that is safe to save: no folders, no control characters. */
export function safeName(name: string | undefined, fallback = "file"): string {
  const clean = (name ?? "").replace(/[\\/:*?"<>|\u0000-\u001f]/g, "_").replace(/^\.+/, "").trim();
  return clean || fallback;
}
