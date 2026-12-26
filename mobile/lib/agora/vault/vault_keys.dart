import 'dart:convert';

import '../api/json_http.dart';
import '../auth/device_wipe.dart' show deviceOwnerKey;
import '../auth/token_store.dart';
import '../features/features_client.dart';
import 'vault_crypto.dart';
import 'vault_fingerprint.dart';

/// The account already has a different vault key (another phone, the web).
/// Replacing it needs the member's explicit confirmation of [currentFingerprint]
/// (server: 409 `key_exists`). [pending] is the key this phone would use instead.
class VaultKeyExists implements Exception {
  VaultKeyExists(this.currentFingerprint, this.pending);

  final String? currentFingerprint;
  final VaultIdentity pending;

  @override
  String toString() => 'This account already has a vault key'
    '${currentFingerprint == null ? '' : ' (${formatFingerprint(currentFingerprint!, groups: 4)}…)'}.';
}

/// Replacing a key needs a sign-in within the last few minutes
/// (server: 401 `reauth_required`). Sign in again, then retry.
class VaultReauthRequired implements Exception {
  @override
  String toString() => 'For your safety, replacing your vault key needs a fresh sign-in.';
}

/// This phone's key compared with the account's.
class VaultKeyState {
  const VaultKeyState({this.me, this.exists, this.changedAt});

  /// The key on this phone; null when there is none and the account's key is elsewhere.
  final VaultIdentity? me;

  /// Set when the account uses another key than this phone.
  final VaultKeyExists? exists;

  /// When the account's key last changed; null for a first key.
  final DateTime? changedAt;
}

/// What this phone keeps for one member: the current seed, seeds of earlier keys (entries locked to them stay
/// openable), the temporary key of a recovery request, and the one for the next request, kept before that is sent. Stored as the plain seed while there is nothing else, so
/// the value older app versions wrote stays valid; otherwise as JSON. One value, so sign-out, shared-phone and
/// "remove my vault key" rules (auth/device_wipe.dart) cover all of it.
class _Ring {
  _Ring({this.seed, this.old = const [], this.temp, this.next});

  factory _Ring.parse(String? stored) {
    if (stored == null) return _Ring();
    if (!stored.startsWith('{')) return _Ring(seed: stored);
    final j = obj(jsonDecode(stored));
    return _Ring(seed: strOrNull(j['seed']), old: strList(j['old']), temp: strOrNull(j['temp']),
      next: strOrNull(j['next']));
  }

  final String? seed;
  final List<String> old;
  final String? temp;
  final String? next;

  /// With [s] as the current seed; the one before it becomes an earlier key.
  _Ring withSeed(String s) => _Ring(seed: s, temp: temp, next: next,
    old: [for (final o in {?seed, ...old}) if (o != s) o]);

  _Ring withOld(List<String> old) => _Ring(seed: seed, old: old, temp: temp, next: next);

  _Ring withRequest({String? temp, String? next}) => _Ring(seed: seed, old: old, temp: temp, next: next);

  String? encode() => old.isEmpty && temp == null && next == null ? seed
    : jsonEncode({'v': 1, 'seed': ?seed, 'old': old, 'temp': ?temp, 'next': ?next});
}

/// Loads or creates this device's vault identity. The private seed is kept
/// only in secure storage (Keychain / Keystore) and never sent anywhere; the
/// public key is registered with `PUT /v1/vault/keys/me` on creation.
///
/// A key is never replaced silently (audit H8): when the account already has
/// another key, [identity] throws [VaultKeyExists] and nothing is stored; the
/// screen shows the current fingerprint and only [replace] (with that
/// fingerprint, after a recent sign-in) swaps it. Same rules as the web
/// client (web/src/lib/vault/keyChange.ts).
///
/// One key per member: another device gets the same key from a key backup file
/// (vault_key_file.dart) or from recovery (vault_recovery.dart).
class VaultKeys {
  VaultKeys(this.store, this.client);

  final TokenStore store;
  final FeaturesClient client;
  /// Where the seed lived before it was tied to the device owner (still used when no owner is recorded).
  static const key = 'agora.vault.x25519_seed';

  /// The keys of [owner] (an Agora user id). Kept across a normal sign-out on this phone; deleted when another
  /// member signs in here, or on request (auth/device_wipe.dart).
  static String keyFor(String owner) => '$key.$owner';

  /// The storage key for the member who owns this phone's data (`agora.device.owner`).
  Future<String> _slot() async {
    final owner = await store.read(deviceOwnerKey);
    if (owner == null) return key;
    final scoped = keyFor(owner);
    final legacy = await store.read(key);
    if (legacy != null) {
      if (await store.read(scoped) == null) await store.write(scoped, legacy);
      await store.delete(key);
    }
    return scoped;
  }

  Future<_Ring> _ring() async => _Ring.parse(await store.read(await _slot()));

  Future<void> _save(_Ring ring) async {
    final slot = await _slot();
    final value = ring.encode();
    await (value == null ? store.delete(slot) : store.write(slot, value));
  }

  /// This phone's key; makes and registers the first one when the account has none.
  Future<VaultIdentity> identity() async => await local() ?? await _register(await VaultIdentity.generate());

  /// This phone's key, or null before one exists here.
  Future<VaultIdentity?> local() async {
    final seed = (await _ring()).seed;
    return seed == null ? null : VaultIdentity.fromSeed(unb64(seed));
  }

  /// This phone's key and whether the account uses it. Sends the phone's key once more, which changes nothing when it
  /// is the account's key and registers it when an earlier registration did not get through.
  Future<VaultKeyState> state() async {
    final me = await local();
    try {
      if (me == null) return VaultKeyState(me: await identity());
      return VaultKeyState(me: me, changedAt: await client.vault.putKey(me.publicKeyB64));
    } on VaultKeyExists catch (e) {
      return VaultKeyState(exists: e);
    } on AgoraApiException catch (e) {
      final t = me == null ? e : _translate(e, me);
      if (t is VaultKeyExists) return VaultKeyState(me: me, exists: t);
      rethrow;
    }
  }

  /// Replace the account's key whose fingerprint the member confirmed
  /// ([expectedFingerprint]) with [pending]. Throws [VaultReauthRequired]
  /// when the sign-in is too old, [VaultKeyExists] when the key changed again.
  Future<VaultIdentity> replace(VaultIdentity pending, String expectedFingerprint) =>
    _register(pending, expectedFingerprint: expectedFingerprint);

  /// Saved here first: if the connection drops while registering, the key is not lost. Put back only when the server
  /// clearly refused.
  Future<VaultIdentity> _register(VaultIdentity id, {String? expectedFingerprint}) async {
    final before = await _ring();
    await _save(before.withSeed(b64(id.seed)));
    try {
      await client.vault.putKey(id.publicKeyB64, expectedFingerprint: expectedFingerprint);
    } on AgoraApiException catch (e) {
      if (e.statusCode < 500) await _save(before);
      throw _translate(e, id);
    }
    return id;
  }

  /// Makes a restored key (a backup file, recovery) this phone's key. The one before it is kept as an earlier key.
  /// Registering it with the account is a separate step ([state], [replace]).
  Future<void> adopt(VaultIdentity id) async => _save((await _ring()).withSeed(b64(id.seed)));

  /// Keeps [id] as an earlier key: entries locked to it can be opened, and this phone's key stays.
  Future<void> keepEarlier(VaultIdentity id) async {
    final ring = await _ring();
    final seed = b64(id.seed);
    if (ring.seed != seed) await _save(ring.withOld([seed, for (final s in ring.old) if (s != seed) s]));
  }

  /// Earlier keys of this member still on this phone.
  Future<List<VaultIdentity>> earlier() async =>
    [for (final s in (await _ring()).old) await VaultIdentity.fromSeed(unb64(s))];

  /// Removes this phone's keys. The key registered with the account is untouched.
  Future<void> forget() async => _save(_Ring());

  /// The temporary key for the next recovery request, kept here BEFORE it is sent: if the answer gets lost, the request
  /// can still be finished here. It stands beside the key of an earlier request, which stays until a request with this
  /// one is seen ([recoveryKey]).
  Future<VaultIdentity> nextRecoveryKey() async {
    final ring = await _ring();
    if (ring.next case final String kept) return VaultIdentity.fromSeed(unb64(kept));
    final id = await VaultIdentity.generate();
    await _save(ring.withRequest(temp: ring.temp, next: b64(id.seed)));
    return id;
  }

  /// The temporary key of the recovery request with this [publicKey], or null when it was not started on this phone.
  Future<VaultIdentity?> recoveryKey(String publicKey) async {
    final ring = await _ring();
    for (final seed in {?ring.temp, ?ring.next}) {
      final id = await VaultIdentity.fromSeed(unb64(seed));
      if (id.publicKeyB64 != publicKey) continue;
      if (seed == ring.next) await _save(ring.withRequest(temp: seed)); // that request exists: it replaces the earlier one
      return id;
    }
    return null;
  }

  /// Keeps [id] for the request (it takes at least a day), or forgets every such key with null.
  Future<void> saveRecoveryKey(VaultIdentity? id) async =>
    _save((await _ring()).withRequest(temp: id == null ? null : b64(id.seed)));

  /// This phone's key fingerprint, or null before a key exists here.
  Future<String?> localFingerprint() async {
    final me = await local();
    return me == null ? null : vaultFingerprint(me.publicKeyB64);
  }

  static Object _translate(AgoraApiException e, VaultIdentity pending) {
    if (e.statusCode == 409) {
      final fp = e.detail?['current_fingerprint'];
      return VaultKeyExists(fp is String ? fp : null, pending);
    }
    if (e.statusCode == 401 && e.code == 'reauth_required') return VaultReauthRequired();
    return e;
  }
}
