/** One envelope to and from what travels, for both kinds of encryption. The checks on an opened message are the same. */
import type { InboxItemWire, MessageBody } from "@/lib/api/securemsg";
import { E2EError, canonicalText } from "./base";
import { checkReceived, decodeEnvelope, encodeEnvelope, parseEnvelope, type Envelope, type Refusal } from "./envelope";
import { openFrom, sealTo, signStatement } from "./pgp";
import { SUITE as PQ_SUITE, decryptMessage, encryptMessage, signText, type Bundle } from "./protocol";
import type { Pin, VaultState } from "./types";

export async function encryptEnvelope(s: VaultState, env: Envelope, targets: Pin[]): Promise<MessageBody> {
  const header = { conv: env.conv, msg: env.msg };
  const expires = env.expires_at ? { expires_in_seconds: Math.round((env.expires_at - env.sent) / 1000) } : {};
  if (s.mode === "openpgp") {
    const ciphertext = await sealTo(encodeEnvelope(env), targets.map((t) => t.openpgp_key!), s.pgp!.privateKey);
    return { mode: "openpgp", header: { v: 2, suite: "openpgp", ...header }, nonce: "", ciphertext, sender_device_id: s.device_id,
      deliveries: targets.map((t) => ({ device_id: t.device_id })), ...expires };
  }
  const bundles: Record<string, Bundle> = Object.fromEntries(targets.map((t) => [t.device_id, t.bundle!]));
  const out = await encryptMessage({ ...s.pq!, device_id: s.device_id }, env.conv, canonicalText(env), bundles, Math.floor(env.sent / 1000), env.msg);
  return { ...out, mode: PQ_SUITE, sender_device_id: s.device_id, ...expires };
}

/** Decrypt with this device's key, check the signature with the pinned key only, then check what was signed. */
export async function openItem(s: VaultState, item: InboxItemWire, pin: Pin, now: number): Promise<{ env: Envelope; refusal: Refusal | null }> {
  if (item.mode !== s.mode || pin.suite !== s.mode || item.header.suite !== s.mode) throw new E2EError("another kind of encryption");
  let env: Envelope;
  if (s.mode === "openpgp") {
    if (item.header.v !== 2) throw new E2EError("old message format");
    env = decodeEnvelope(await openFrom(item.ciphertext, pin.openpgp_key!, s.pgp!.privateKey));
  } else {
    if (!item.wrapped_key) throw new E2EError("no key for this device");
    const inner = await decryptMessage({ ...s.pq!, device_id: s.device_id }, { ...item, wrapped_key: item.wrapped_key }, { [pin.device_id]: pin.bundle!, ...(item.sender_device ? { [item.sender_device.device_id]: pin.bundle! } : {}) });
    env = parseEnvelope(inner.body);
    if (inner.from_device !== env.from.device || inner.from_user !== env.from.user) throw new E2EError("sender mismatch");
  }
  const refusal = checkReceived(env, { header: item.header, senderUser: item.sender_user_id, senderDevice: item.sender_device?.device_id ?? "", pinnedFpr: pin.fpr,
    me: { user: s.user_id, device: s.device_id, fpr: s.fpr }, now });
  return { env, refusal };
}

/** Sign a statement this client wrote (registering, approving or recovering a device). */
export async function prove(s: Pick<VaultState, "mode" | "pgp" | "pq">, statement: string): Promise<string | ReturnType<typeof signText>> {
  return s.mode === "openpgp" ? signStatement(statement, s.pgp!.privateKey) : signText(s.pq!, statement);
}
