/** Simulated browsers, members and a hostile server for the secure-messages tests. Import before anything that loads
 * openpgp.js, in a file marked `@vitest-environment node` (its Uint8Array checks fail inside jsdom). */
import { IDBFactory } from "fake-indexeddb";
import { makeSecureServer, type MockSecureServer } from "@/lib/api/mock/securemsg";
import { closeKeystore } from "@/lib/keystore/keystore";
import type { SecureApi, Suite } from "@/lib/api/securemsg";
import { SecureDevice } from "../client";
import { closeDb } from "../db";
import { buildEnvelope, encodeEnvelope, type Envelope } from "../envelope";
import { randomId } from "../base";
import { setKdfCostForTests } from "../kdf";
import { sealTo } from "../pgp";

const g = globalThis as unknown as { window?: unknown };
g.window ??= { sessionStorage: { clear() {} }, localStorage: { clear() {} } };
setKdfCostForTests({ m: 32, t: 1, p: 1 });

export const PASS = "correct horse battery staple";

/** One browser profile. Work for a member's second device must run inside its own. */
export class Browser {
  private idb = new IDBFactory();
  async run<T>(fn: () => Promise<T>): Promise<T> {
    const before = globalThis.indexedDB;
    await closeKeystore(); await closeDb();
    globalThis.indexedDB = this.idb;
    try { return await fn(); } finally { await closeKeystore(); await closeDb(); globalThis.indexedDB = before; }
  }
}
export const NAMES: Record<string, string> = { u_alice: "Alice Example", u_bob: "Bob Example", u_carol: "Carol Example", u_mallory: "Mallory Example" };
export const server = (o: { pq?: boolean } = {}) => makeSecureServer({ ...o, names: (u) => NAMES[u] ?? u });

export function member(s: MockSecureServer, userId: string, mode: Suite = "openpgp", api: SecureApi = s.apiFor(userId)): Promise<SecureDevice> {
  return SecureDevice.create({ api, userId, mode, passphrase: PASS, name: "Laptop" });
}
export const person = (u: string) => ({ user_id: u, display_name: NAMES[u] ?? u });
export const direct = async (d: SecureDevice, u: string) => (await d.openDirect(person(u))).thread;
export const texts = async (d: SecureDevice, thread: string) => (await d.messages(thread)).items.map((m) => m.body);

/** Post any envelope signed with `from`'s real key, as a modified client could. */
export async function sendRaw(s: MockSecureServer, from: SecureDevice, to: SecureDevice[], change: Partial<Envelope> & { raw?: Uint8Array } = {}): Promise<void> {
  const party = (d: SecureDevice) => ({ user: d.userId, device: d.deviceId, fpr: d.state.fpr });
  const { raw, ...rest } = change;
  const env = { ...buildEnvelope({ conv: randomId(), msg: randomId(), from: party(from), to: to.map(party), sent: Date.now(), expires_at: null, group: null, body: "x" }), ...rest } as Envelope;
  const ciphertext = await sealTo((raw ?? encodeEnvelope(env)) as Uint8Array<ArrayBuffer>, to.map((d) => d.state.pgp!.publicKey), from.state.pgp!.privateKey);
  await s.apiFor(from.userId).send({ mode: "openpgp", header: { v: 2, suite: "openpgp", conv: env.conv, msg: env.msg }, nonce: "", ciphertext, sender_device_id: from.deviceId,
    deliveries: to.map((d) => ({ device_id: d.deviceId })) });
}
