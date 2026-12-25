/** What the sealed archive holds. All of it is encrypted on this device; none of it is sent to Agora. */
import type { InboxItemWire, MessageBody, Suite } from "@/lib/api/securemsg";
import type { Bundle, DeviceState } from "./protocol";

/** One key of one device of one person, remembered on this device. */
export interface Pin {
  fpr: string;
  device_id: string;
  suite: Suite;
  openpgp_key: string | null;
  bundle: Bundle | null;
  first_seen: number;
  /** trusted: messages are encrypted to it and accepted from it. new: waits for your decision. refused: you said no.
   * retired: they removed it; kept only to check messages it had already sent. */
  state: "trusted" | "new" | "refused" | "retired";
  /** When this device noticed the removal: a message written later than that was not written by its owner. */
  retired_at?: number;
  /** The person approved this device from one you already trusted (their signature was checked here). */
  endorsed?: boolean;
  /** The key cannot be used at the moment (it has expired). */
  unusable?: boolean;
}
export type Alarm = "reset" | "history";
export interface Contact {
  name: string | null;
  pins: Pin[];
  /** Where Agora's list of this person's device changes stood when last seen; it may only grow. */
  hist: { seq: number; head: string } | null;
  /** The keys you compared with this person. */
  verified: { fprs: string[]; at: number } | null;
  alarm: Alarm | null;
}
export type ContactStatus = "unknown" | "no_devices" | "unverified" | "verified" | "changed";

export interface Conversation {
  /** Local key: "d:<user id>" for one person (whatever conversation ids are used), "g:<conv id>" for a group. */
  thread: string;
  conv: string;
  kind: "direct" | "group";
  /** The other people, as this device accepted them. */
  members: string[];
  title: string | null;
  updated: number;
  unread: number;
  preview: { text: string; from: string; at: number; expires_at: number | null } | null;
  /** Disappearing messages: the length new messages get, in seconds (0 = keep). */
  ttl: number;
  muted?: boolean;
  /** Text typed here and not sent yet, kept when the page locks or closes. */
  draft?: string;
  /** Groups only. */
  owner?: string;
  version?: number;
  /** People Agora lists in this group whom you have not accepted yet: nothing is sent until you decide. */
  joining?: string[];
  left?: boolean;
}

export interface StoredMessage {
  id: string;
  thread: string;
  kind: "msg" | "note";
  from_user: string;
  body: string;
  sent: number;
  received: number;
  outgoing: boolean;
  /** Deleted from this device at this time (set by the sender, inside the signed message). */
  expires_at: number | null;
  /** The key that signed it, and whether you had compared that key when it arrived. */
  fpr?: string;
  verified?: boolean;
  status?: "sending" | "sent" | "failed";
  error?: string;
  /** Outgoing: when Agora deletes copies nobody has picked up. */
  server_expires_at?: string;
  /** Outgoing: people who did not get a copy (their mailbox is full, or no device yet). */
  missed?: string[];
  /** Outgoing and not confirmed yet: the exact encrypted message, so trying again cannot send it twice. */
  wire?: MessageBody;
}
export type HeldReason = "new_key" | "refused_key" | "unknown_sender" | "group" | "clock";
/** A message kept aside, still encrypted, because its key or its sender is not one you accepted, or (`clock`, with the
 * signed time in `sent`) because its time does not fit this device's clock. */
export interface HeldItem { item: InboxItemWire; from_user: string; reason: HeldReason; at: number; thread: string | null; sent?: number }

export interface VaultState {
  v: 2;
  mode: Suite;
  user_id: string;
  /** Empty until Agora has confirmed this device (enroll.ts finishes that at the next unlock). */
  device_id: string;
  device_state: "active" | "pending" | "removed";
  created: number;
  /** Armored private key. It has no passphrase of its own here: the whole record is sealed. */
  pgp?: { privateKey: string; publicKey: string };
  pq?: DeviceState;
  prekey_rotated?: number;
  fpr: string;
  /** Random key that turns message and conversation ids into the opaque record names used on disk. */
  names_key: string;
  contacts: Record<string, Contact>;
  conversations: Record<string, Conversation>;
  /** conversation id -> thread */
  convs: Record<string, string>;
  next_seq: number;
  prefs: { idle_minutes: number };
  backup_at: number | null;
  /** The device name the member chose, until Agora has it. */
  new_name?: string;
}
