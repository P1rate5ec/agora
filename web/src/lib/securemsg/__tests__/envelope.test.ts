import { describe, expect, it } from "vitest";
import vectors from "../__fixtures__/agora-pgp-v2.json";
import { b64d, canonicalText, sha256Hex, utf8 } from "../base";
import { buildEnvelope, checkReceived, decodeEnvelope, encodeEnvelope, problem, type Envelope } from "../envelope";

type Ctx = typeof vectors.received_context;
const HERE = ["replay", "conversation"]; // judged where the device's memory is: receive.ts (client.test.ts, groups.test.ts)

describe("message format agora-pgp/v2 (vectors shared with services/)", () => {
  it.each(vectors.valid.map((v) => [v.name, v] as const))("writes and reads %s byte for byte", async (_n, v) => {
    const env = v.envelope as Envelope;
    expect(problem(env)).toBeNull();
    if (v.canonical !== null) expect(canonicalText(env)).toBe(v.canonical);
    expect(await sha256Hex(utf8(canonicalText(env)))).toBe(v.canonical_sha256);
    const bytes = encodeEnvelope(env);
    expect(bytes.length).toBe(v.padded_length);
    expect(await sha256Hex(bytes)).toBe(v.padded_sha256);
    expect(decodeEnvelope(bytes)).toEqual(env);
  });
  it.each(vectors.bad_plaintext.map((v) => [v.name, v.base64] as const))("refuses %s", (_n, base64) => {
    expect(() => decodeEnvelope(b64d(base64))).toThrow(/bad envelope/);
  });
  it.each(vectors.received.map((v) => [v.name, v] as const))("judges a received message: %s", (_n, v) => {
    const c = { ...vectors.received_context, ...v.context } as Ctx;
    const got = checkReceived(v.envelope as Envelope, { header: c.header, senderUser: c.sender_user_id, senderDevice: c.sender_device_id, pinnedFpr: c.pinned_fpr, me: c.me, now: c.now });
    if (HERE.includes(v.expect ?? "")) expect([null, v.expect]).toContain(got);
    else expect(got).toBe(v.expect);
  });
  it("hides the length: one word and a paragraph take the same room", () => {
    const base = { conv: "c".repeat(22), msg: "m".repeat(22), from: { user: "a", device: "d1", fpr: "A".repeat(64) }, to: [{ user: "b", device: "d2", fpr: "B".repeat(64) }], sent: 1_800_000_000_000, expires_at: null, group: null };
    const size = (n: number) => encodeEnvelope(buildEnvelope({ ...base, body: "x".repeat(n) })).length;
    expect(new Set([1, 2, 50, 51, 100, 500].map(size))).toEqual(new Set([1024]));
  });
});
