/// Which keys this phone accepts. The rules, all decided here and never by the server (web: lib/securemsg/trust.ts):
/// - The first keys seen for a person are remembered ("pinned").
/// - A key that was not pinned is never used and never believed until the member decides. While someone has such a key,
///   nothing is sent to them. If the member had compared safety numbers, only comparing again (or first dropping the
///   verification) unblocks them.
/// - A key its owner removed is no longer used for sending, and stays only to check messages it had already signed.
/// - Agora's list of device changes may only grow. If it ever shows a different past, sending stops too.
library;

import 'api.dart';
import 'models.dart';

List<Pin> trustedPins(Contact? c) => [for (final p in c?.pins ?? const <Pin>[]) if (p.state == PinState.trusted) p];
List<Pin> freshPins(Contact? c) => [for (final p in c?.pins ?? const <Pin>[]) if (p.state == PinState.fresh) p];

/// Trusted keys that also work right now (an ended one stays trusted, but nothing can be encrypted to it).
List<Pin> sendablePins(Contact? c) => [for (final p in trustedPins(c)) if (!p.unusable) p];

enum ContactStatus { unknown, noDevices, unverified, verified, changed }

ContactStatus statusOf(Contact? c) {
  if (c == null || (c.pins.isEmpty && c.hist == null && c.alarm == null)) return ContactStatus.unknown;
  if (c.alarm != null || freshPins(c).isNotEmpty) return ContactStatus.changed;
  final t = trustedPins(c);
  if (t.isEmpty) return ContactStatus.noDevices;
  return c.verified != null && t.every((p) => c.verified!.fprs.contains(p.fpr)) ? ContactStatus.verified : ContactStatus.unverified;
}

/// A checked answer of the key directory about one person. [devices] carry fingerprints computed on this phone.
class Seen {
  const Seen({required this.devices, this.unusable = const [], this.hist, this.endorsed = const {}, this.reset = false,
    this.broken = false, this.name});

  final List<ListedDevice> devices;

  /// Fingerprints of listed devices whose key cannot be used now (ended, damaged).
  final List<String> unusable;
  final ({int seq, String head})? hist;

  /// Fingerprints whose approval by an already trusted device was checked here.
  final Set<String> endorsed;
  final bool reset;

  /// The history does not extend the one seen before, or does not match the device list.
  final bool broken;
  final String? name;
}

/// Folds a fresh directory answer into what is pinned.
void noteDirectory(VaultState s, String user, Seen seen, int now) {
  final c = s.contact(user);
  if ((seen.name ?? '').isNotEmpty) c.name = seen.name;
  final own = user == s.userId;
  final first = c.pins.isEmpty && c.hist == null && c.alarm == null && c.verified == null && !own;
  for (final d in seen.devices) {
    final p = c.pins.where((x) => x.fpr == d.fingerprint).firstOrNull;
    if (p == null) {
      c.pins.add(Pin(fpr: d.fingerprint, deviceId: d.deviceId, openpgpKey: d.openpgpKey, firstSeen: now,
        state: first && !seen.broken ? PinState.trusted : PinState.fresh, endorsed: seen.endorsed.contains(d.fingerprint)));
      continue;
    }
    // Same key: take the current device id and renewed key material (it is signed by that same key).
    p..deviceId = d.deviceId..openpgpKey = d.openpgpKey..unusable = false;
    if (p.state == PinState.retired) p.state = PinState.fresh; // it had left and is back: ask again
  }
  for (final p in c.pins) {
    if (seen.unusable.contains(p.fpr)) p.unusable = true;
  }
  final listed = {for (final d in seen.devices) d.fingerprint, ...seen.unusable};
  c.pins.removeWhere((p) => p.state == PinState.fresh && !listed.contains(p.fpr));
  for (final p in c.pins) {
    if (!listed.contains(p.fpr) && p.state == PinState.trusted && !(own && p.deviceId == s.deviceId)) p.state = PinState.retired;
  }
  final old = [for (final p in c.pins)
    if (p.state == PinState.retired || (p.state == PinState.refused && !listed.contains(p.fpr))) p];
  for (final p in old.take(old.length > 30 ? old.length - 30 : 0)) {
    c.pins.remove(p);
  }
  if (seen.broken) {
    c.alarm = 'history';
  } else {
    if (seen.reset && !first) c.alarm ??= 'reset';
    if (seen.hist != null && seen.hist!.seq > 0) c.hist = seen.hist;
  }
}

/// The member accepts the new keys. [compared]: they compared the number. For someone verified before, accepting
/// without comparing is refused. [shown] are the new fingerprints that were on the screen: a key that arrived in
/// between is not accepted by accident.
bool acceptKeys(VaultState s, String user, List<String> shown, {required bool compared, required int now}) {
  final c = s.contact(user);
  final fresh = freshPins(c);
  if (fresh.any((p) => !shown.contains(p.fpr))) return false;
  if (c.verified != null && !compared) return false;
  for (final p in fresh) {
    p.state = PinState.trusted;
  }
  if (c.alarm == 'history') c.hist = null; // start again from the history as it is now
  c.alarm = null;
  if (compared) c.verified = (fprs: [for (final p in trustedPins(c)) p.fpr], at: now);
  return true;
}

/// One of the member's own devices, after they compared its fingerprint. Their other new devices keep waiting.
bool acceptOwn(VaultState s, String fpr) {
  final c = s.contact(s.userId);
  final p = c.pins.where((x) => x.fpr == fpr && (x.state == PinState.fresh || x.state == PinState.trusted)).firstOrNull;
  if (p == null) return false;
  p.state = PinState.trusted;
  if (freshPins(c).isEmpty && c.alarm == 'reset') c.alarm = null;
  return true;
}

/// Keep using only the devices already known: the new ones get nothing and are not believed.
void refuseKeys(VaultState s, String user, List<String> shown) {
  final c = s.contact(user);
  for (final p in freshPins(c)) {
    if (shown.contains(p.fpr)) p.state = PinState.refused;
  }
  if (c.alarm == 'reset') c.alarm = null;
}

/// Records the comparison, or drops it with null. False when the keys changed while the number was on the screen.
bool setVerified(VaultState s, String user, List<String>? fprs, int now) {
  final c = s.contact(user);
  if (fprs == null) {
    c.verified = null;
    return true;
  }
  final t = [for (final p in trustedPins(c)) p.fpr];
  if (c.alarm != null || t.isEmpty || t.length != fprs.length || t.any((f) => !fprs.contains(f))) return false;
  c.verified = (fprs: fprs, at: now);
  return true;
}

/// Ask the member to reconsider devices they had refused.
void reconsider(VaultState s, String user) {
  for (final p in s.contact(user).pins) {
    if (p.state == PinState.refused) p.state = PinState.fresh;
  }
}

/// A signing key accepted for reading: trusted, or trusted once and since removed by its owner.
Pin? readable(Contact? c, String fpr) => c?.pins
  .where((p) => p.fpr == fpr && (p.state == PinState.trusted || p.state == PinState.retired)).firstOrNull;
