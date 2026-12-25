/**
 * The signed message format `agora-pgp/v2` (services/agora/modules/securemsg/envelope.py is the reference; both sides
 * share the test vectors in __fixtures__/agora-pgp-v2.json). What is signed says which conversation, which message, who
 * sent it from which key, every device it is for, when, until when, and in a group the title and members, so nothing
 * can be changed or reused elsewhere. Reading is strict: anything that is not exactly this is not an Agora message.
 */
import { E2EError, canonicalText, utf8, type Bytes } from "./base";

export const FORMAT = "agora-pgp/v2";
export const MAX_BODY_BYTES = 100_000;
export const MAX_TITLE = 80;
export const MAX_GROUP = 10;
export const PAD_BUCKETS = [256, 1024, 4096, 16384, 65536, 262144];
const MIN_SENT = 1_704_067_200_000; // 2024-01-01T00:00:00Z
const MINUTE = 60_000;
const DAY = 86_400_000;
export const MAX_FUTURE = 5 * MINUTE;
export const MAX_AGE = 31 * DAY;
const CONV = /^[A-Za-z0-9_-]{8,64}$/;
const MSG = /^[A-Za-z0-9_-]{8,64}={0,2}$/;
const ID = /^[A-Za-z0-9_.:@-]{1,64}$/;
const FPR = /^(?:[0-9A-F]{40}|[0-9A-F]{64})$/;
/** Exactly what Python's str.strip() calls blank, so both sides accept the same texts. */
const BLANK = /^(?:(?!\uFEFF)\s|[\x1c-\x1f\x85])*$/;

export interface Party { user: string; device: string; fpr: string }
export interface GroupInfo { title: string; members: string[]; version: number }
export interface Envelope {
  v: 2; t: typeof FORMAT; conv: string; msg: string; from: Party; to: Party[]; sent: number; expires_at: number | null;
  group: GroupInfo | null; body: string;
}

const isStr = (v: unknown, rx: RegExp): v is string => typeof v === "string" && rx.test(v);
const isInt = (v: unknown): v is number => typeof v === "number" && Number.isSafeInteger(v) && v >= 0;
const keysAre = (v: unknown, keys: string): v is Record<string, unknown> =>
  !!v && typeof v === "object" && !Array.isArray(v) && Object.keys(v).sort().join() === keys;
const party = (v: unknown): v is Party => keysAre(v, "device,fpr,user") && isStr(v.user, ID) && isStr(v.device, ID) && isStr(v.fpr, FPR);
const wellFormed = (s: string) => !/[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/.test(s);
const rising = (a: string[]) => a.every((x, i) => i === 0 || a[i - 1]! < x);

/** Why `env` is not a valid envelope (shape and limits only), or null. */
export function problem(env: unknown): string | null {
  if (!keysAre(env, "body,conv,expires_at,from,group,msg,sent,t,to,v")) return "fields";
  if (env.v !== 2 || env.t !== FORMAT) return "version";
  if (!isStr(env.conv, CONV) || !isStr(env.msg, MSG)) return "ids";
  const to = env.to;
  if (!party(env.from) || !Array.isArray(to) || to.length < 1 || to.length > 100 || !to.every(party)) return "people";
  const devices = to.map((d) => d.device);
  if (!rising(devices) || devices.includes(env.from.device)) return "people";
  const ends = env.expires_at;
  if (!isInt(env.sent) || env.sent < MIN_SENT) return "time";
  if (ends !== null && !(isInt(ends) && env.sent + MINUTE <= ends && ends <= env.sent + 365 * DAY)) return "time";
  if (groupProblem(env.group, new Set([env.from.user, ...to.map((d) => d.user)]))) return "group";
  const body = env.body;
  if (typeof body !== "string" || BLANK.test(body) || !wellFormed(body) || utf8(body).length > MAX_BODY_BYTES) return "body";
  return null;
}
function groupProblem(g: unknown, users: Set<string>): boolean {
  if (g === null) return users.size > 2;
  if (!keysAre(g, "members,title,version")) return true;
  if (typeof g.title !== "string" || [...g.title].length > MAX_TITLE || !wellFormed(g.title)) return true;
  if (!isInt(g.version) || g.version < 1 || !Array.isArray(g.members)) return true;
  const m = g.members as unknown[];
  if (m.length < 2 || m.length > MAX_GROUP || !m.every((x) => isStr(x, ID)) || !rising(m as string[])) return true;
  return [...users].some((u) => !m.includes(u));
}

export function buildEnvelope(o: Omit<Envelope, "v" | "t">): Envelope {
  const env: Envelope = {
    v: 2, t: FORMAT, ...o,
    to: [...o.to].sort((a, b) => (a.device < b.device ? -1 : a.device > b.device ? 1 : 0)),
    group: o.group ? { ...o.group, members: [...o.group.members].sort() } : null,
  };
  const p = problem(env);
  if (p) throw new E2EError(`bad envelope: ${p}`);
  return env;
}

export function padBytes(data: Uint8Array): Bytes {
  const size = PAD_BUCKETS.find((b) => b >= data.length + 4);
  if (size === undefined) throw new E2EError("message too large");
  const out = new Uint8Array(size);
  new DataView(out.buffer).setUint32(0, data.length);
  out.set(data, 4);
  return out;
}

/** The exact bytes to sign and encrypt: length, canonical JSON, zero padding to the smallest bucket. */
export function encodeEnvelope(env: Envelope): Bytes {
  return padBytes(utf8(canonicalText(env)));
}

/** Strict inverse of `encodeEnvelope`: any other byte string for the same content is refused. */
export function decodeEnvelope(padded: Uint8Array): Envelope {
  if (!PAD_BUCKETS.includes(padded.length)) throw new E2EError("bad envelope: padding");
  const n = new DataView(padded.buffer, padded.byteOffset).getUint32(0);
  if (n > padded.length - 4 || PAD_BUCKETS.find((b) => b >= n + 4) !== padded.length) throw new E2EError("bad envelope: padding");
  for (let i = 4 + n; i < padded.length; i++) if (padded[i] !== 0) throw new E2EError("bad envelope: padding");
  let text: string;
  try {
    text = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(padded.subarray(4, 4 + n));
  } catch {
    throw new E2EError("bad envelope: json");
  }
  return parseEnvelope(text);
}
/** The JSON part alone (the post-quantum suite pads and signs around it). */
export function parseEnvelope(text: string): Envelope {
  let env: unknown;
  let same: boolean;
  try {
    env = JSON.parse(text);
    same = canonicalText(env) === text;
  } catch {
    throw new E2EError("bad envelope: json");
  }
  if (!same) throw new E2EError("bad envelope: encoding");
  const p = problem(env);
  if (p) throw new E2EError(`bad envelope: ${p}`);
  return env as Envelope;
}

export type Refusal = "sender" | "header" | "not_for_me" | "conversation" | "time" | "expired";
/** Why a decoded, signature-checked envelope must not be shown, or null. `pinnedFpr` is the key that verified the
 * signature, from this device's own pins. Replays are checked by the caller (vault.hasSeen). Whether the
 * conversation and its people fit what this device knows is checked in receive.ts. */
export function checkReceived(env: Envelope, o: {
  header: { conv: string; msg: string }; senderUser: string; senderDevice: string; pinnedFpr: string; me: Party; now: number;
}): Refusal | null {
  if (env.from.user !== o.senderUser || env.from.device !== o.senderDevice || env.from.fpr !== o.pinnedFpr) return "sender";
  if (env.conv !== o.header.conv || env.msg !== o.header.msg) return "header";
  const mine = env.to.filter((d) => d.device === o.me.device);
  if (mine.length !== 1 || mine[0]!.user !== o.me.user || mine[0]!.fpr !== o.me.fpr) return "not_for_me";
  if (env.group && !env.group.members.includes(o.me.user)) return "conversation";
  if (env.sent > o.now + MAX_FUTURE || env.sent < o.now - MAX_AGE) return "time";
  if (env.expires_at !== null && env.expires_at <= o.now) return "expired";
  return null;
}
