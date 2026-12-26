/** Turn anything that can go wrong into a sentence a member can act on. Library and server internals never show. */
import { ApiError, isAbortError } from "@/lib/api/http";
import { E2EError, SecureError, type SecureCode } from "./base";

interface Detail { code?: unknown; message?: unknown; device_ids?: unknown }
export function serverDetail(e: unknown): Detail | null {
  const d = (e as { detail?: unknown } | null)?.detail;
  return d && typeof d === "object" && !Array.isArray(d) ? (d as Detail) : null;
}
export const serverCode = (e: unknown): string | null => {
  const c = serverDetail(e)?.code;
  return typeof c === "string" ? c : null;
};
const status = (e: unknown): number | null => {
  const s = (e as { status?: unknown } | null)?.status;
  return typeof s === "number" ? s : null;
};

const TEXT: Record<string, [SecureCode, string]> = {
  key_in_use: ["bad_key", "This key already belongs to another member. Make a new key instead."],
  key_removed: ["bad_key", "This key was removed from your account earlier, so it cannot be used again. Make a new key instead."],
  key_has_identity: ["bad_key", "This key still says who you are, so Agora refused it. Make a new key instead."],
  weak_key: ["bad_key", "This key is not strong enough. Make a new key instead."],
  key_expired: ["bad_key", "This key has ended or ends within a week. Make a new key, or give yours a later end date first."],
  bad_key: ["bad_key", "Agora could not accept this key. Make a new key instead."],
  too_many_devices: ["bad_key", "You already have the most devices allowed. Remove one you no longer use first."],
  bad_challenge: ["server", "This took too long. Try again."],
  bad_proof: ["server", "Agora could not confirm that this key is yours. Try again."],
  device_pending: ["device_pending", "This device is waiting for your approval from another device."],
  group_needed: ["group_changed", "A conversation with more than one person needs a group. Start a group instead."],
  not_in_group: ["group_changed", "You are not in this group any more."],
  group_full: ["group_changed", "This group is full."],
  not_allowed: ["not_reachable", "You can only write to your connections and people in your groups."],
  mailbox_full: ["server", "Their mailbox is full. They need to open Secure messages before they can get more."],
  slow_down: ["server", "You are doing this very often. Wait a few minutes and try again."],
  recovery_wait: ["recovery_wait", "The waiting time is not over yet."],
  suite_off: ["server", "This kind of encryption is switched off here."],
  message_id_used: ["server", "This message could not be sent. Write it again."],
  bad_message: ["server", "Agora did not accept this message. Try again."],
  reauth_required: ["reauth", "For your safety, sign in again first. You will come back to this page."],
};

export function toSecureError(e: unknown): SecureError {
  if (e instanceof SecureError) return e;
  if (isAbortError(e)) return new SecureError("offline", "That was interrupted. Try again.");
  const code = serverCode(e);
  if (code && TEXT[code]) return new SecureError(...TEXT[code]);
  const st = status(e);
  if (st === 0) return new SecureError("offline", "Could not reach Agora. Check your connection and try again.");
  if (st === 404 && /device not found/i.test(e instanceof Error ? e.message : "")) return new SecureError("device_removed", "This device is no longer on your account. Messages already here can still be read.");
  if (st === 404) return new SecureError("server", "Agora could not find that. It may have changed; reload the page.");
  if (st === 401) return new SecureError("server", "Your session has ended. Sign in again.");
  if (st === 429) return new SecureError("server", "Too many tries. Wait a moment and try again.");
  if (st !== null && st >= 500) return new SecureError("server", "Agora had a problem on its side. Try again in a moment.");
  if (e instanceof ApiError && typeof e.detail === "string") return new SecureError("server", e.message);
  if (e instanceof E2EError) return new SecureError("damaged", "This could not be decrypted or checked.");
  return new SecureError("server", "Something went wrong. Try again.");
}
export const plainError = (e: unknown): string => toSecureError(e).message;
/** Worth trying again later with nothing changed: the network, or the server's side. */
export function isTemporary(e: unknown): boolean {
  const st = status(e);
  return isAbortError(e) || st === 0 || st === 401 || st === 429 || (st !== null && st >= 500);
}
