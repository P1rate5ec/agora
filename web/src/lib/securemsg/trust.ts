/**
 * Which keys this device accepts. The rules, all decided here and never by the server:
 * - The first keys seen for a person are remembered ("pinned").
 * - A key that was not pinned is never used and never believed until the member decides. While someone has such a key,
 *   nothing is sent to them. If the member had compared safety numbers, only comparing again (or first dropping the
 *   verification) unblocks them.
 * - A key they removed is no longer used for sending, and stays only to check messages it had already signed.
 * - Agora's list of device changes may only grow. If it ever shows a different past, sending stops too.
 * Pure functions on VaultState: easy to test, safe to run again when another tab got in between.
 */
import type { PublicDevice } from "@/lib/api/securemsg";
import { oneLine } from "./base";
import type { Contact, ContactStatus, Pin, VaultState } from "./types";

export function contactOf(s: VaultState, user: string): Contact {
  return (s.contacts[user] ??= { name: null, pins: [], hist: null, verified: null, alarm: null });
}
export const trustedPins = (c: Contact | undefined): Pin[] => (c?.pins ?? []).filter((p) => p.state === "trusted");
/** Trusted keys that also work right now (an expired one stays trusted, but nothing can be encrypted to it). */
export const sendablePins = (c: Contact | undefined): Pin[] => trustedPins(c).filter((p) => !p.unusable);
const known = (c: Contact) => c.pins.some((p) => p.state !== "new");

export function statusOf(c: Contact | undefined): ContactStatus {
  if (!c || (!c.pins.length && !c.hist && !c.alarm)) return "unknown";
  if (c.alarm || c.pins.some((p) => p.state === "new")) return "changed";
  const t = trustedPins(c);
  if (!t.length) return "no_devices";
  return c.verified && t.every((p) => c.verified!.fprs.includes(p.fpr)) ? "verified" : "unverified";
}
export function retire(p: Pin, now: number): void { p.state = "retired"; p.retired_at = now; }
/** Was this person compared before (so a change needs a new comparison)? */
export const wasVerified = (c: Contact | undefined): boolean => !!c?.verified;

function pin(d: PublicDevice, state: Pin["state"], now: number, endorsed = false): Pin {
  return { fpr: d.fingerprint, device_id: d.device_id, suite: d.suite, openpgp_key: d.openpgp_key, bundle: d.bundle, first_seen: now, state, ...(endorsed ? { endorsed } : {}) };
}

export interface Seen {
  devices: PublicDevice[];
  /** Fingerprints of listed devices whose key cannot be used now (expired, damaged). */
  unusable: string[];
  hist: { seq: number; head: string } | null;
  /** Fingerprints whose approval by an already trusted device was checked here. */
  endorsed: Set<string>;
  reset: boolean;
  /** The history does not extend the one seen before, or does not match the device list. */
  broken: boolean;
  name: string | null;
}
/** Fold a fresh directory answer into what is pinned. `devices` must already carry fingerprints computed HERE. */
export function noteDirectory(s: VaultState, user: string, seen: Seen, now: number): void {
  const c = contactOf(s, user);
  if (seen.name) c.name = oneLine(seen.name) || c.name;
  const own = user === s.user_id;
  const first = !known(c) && !c.pins.length && !c.hist && !c.alarm && !c.verified && !own;
  for (const d of seen.devices) {
    const p = c.pins.find((x) => x.fpr === d.fingerprint);
    if (p) {
      // Same key: take the current device id and renewed key material (it is signed by that same key).
      p.device_id = d.device_id;
      p.openpgp_key = d.openpgp_key;
      p.bundle = d.bundle;
      delete p.unusable;
      if (p.state === "retired") { p.state = "new"; delete p.retired_at; } // it had left and is back: ask again
    } else {
      c.pins.push(pin(d, first && !seen.broken ? "trusted" : "new", now, seen.endorsed.has(d.fingerprint)));
    }
  }
  for (const p of c.pins) if (seen.unusable.includes(p.fpr)) p.unusable = true;
  const listed = new Set([...seen.devices.map((d) => d.fingerprint), ...seen.unusable]);
  c.pins = c.pins.filter((p) => listed.has(p.fpr) || p.state !== "new");
  for (const p of c.pins) if (!listed.has(p.fpr) && p.state === "trusted" && !(own && p.fpr === s.fpr)) retire(p, now);
  // Keep a sensible number of old keys.
  const old = c.pins.filter((p) => p.state === "retired" || (p.state === "refused" && !listed.has(p.fpr)));
  if (old.length > 30) { const drop = new Set(old.slice(0, old.length - 30)); c.pins = c.pins.filter((p) => !drop.has(p)); }
  if (seen.broken) c.alarm = "history";
  else {
    if (seen.reset && !first) c.alarm = c.alarm ?? "reset";
    if (seen.hist && seen.hist.seq > 0) c.hist = seen.hist;
  }
}

/** The member accepts the new keys. After a comparison pass `compared`: the exact fingerprints they saw. For someone
 * verified before, accepting without comparing is refused. `shown` are the new fingerprints that were on screen: a key
 * that arrived in between is not accepted by accident. */
export function acceptKeys(s: VaultState, user: string, shown: string[], compared: boolean, now: number): boolean {
  const c = contactOf(s, user);
  const fresh = c.pins.filter((p) => p.state === "new");
  if (fresh.some((p) => !shown.includes(p.fpr))) return false;
  if (c.verified && !compared) return false;
  for (const p of fresh) p.state = "trusted";
  if (c.alarm === "history") c.hist = null; // start again from the history as it is now
  c.alarm = null;
  if (compared) c.verified = { fprs: trustedPins(c).map((p) => p.fpr), at: now };
  return true;
}
/** One of the member's own devices, after they compared its fingerprint. Their other new devices keep waiting. */
export function acceptOwn(s: VaultState, fpr: string): boolean {
  const c = contactOf(s, s.user_id);
  const p = c.pins.find((x) => x.fpr === fpr && (x.state === "new" || x.state === "trusted"));
  if (!p) return false;
  p.state = "trusted";
  if (!c.pins.some((x) => x.state === "new") && c.alarm === "reset") c.alarm = null;
  return true;
}
/** Keep using only the devices already known: the new ones get nothing and are not believed. */
export function refuseKeys(s: VaultState, user: string, shown: string[]): void {
  const c = contactOf(s, user);
  for (const p of c.pins) if (p.state === "new" && shown.includes(p.fpr)) p.state = "refused";
  if (c.alarm === "reset") c.alarm = null;
}
export function setVerified(s: VaultState, user: string, fprs: string[] | null, now: number): boolean {
  const c = contactOf(s, user);
  if (!fprs) { c.verified = null; return true; }
  const t = trustedPins(c).map((p) => p.fpr);
  if (c.alarm || t.length !== fprs.length || t.some((f) => !fprs.includes(f))) return false; // changed while it was on screen
  c.verified = { fprs, at: now };
  return true;
}
/** Ask the member to reconsider devices they had refused. */
export function reconsider(s: VaultState, user: string): void {
  for (const p of contactOf(s, user).pins) if (p.state === "refused") p.state = "new";
}

/** Agora's list of my own devices was not the one seen before. The member has read about it: start from the list as it is. */
export function dismissOwnAlarm(s: VaultState): void {
  const c = contactOf(s, s.user_id);
  if (c.alarm === "history") { c.alarm = null; c.hist = null; }
}

/** A signing key accepted for reading: pinned as trusted, or trusted once and since removed by its owner. */
export function readable(c: Contact | undefined, fpr: string): Pin | null {
  return c?.pins.find((p) => p.fpr === fpr && (p.state === "trusted" || p.state === "retired")) ?? null;
}
