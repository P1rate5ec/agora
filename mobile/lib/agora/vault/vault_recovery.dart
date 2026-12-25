/// Vault key recovery, protocol `agora-vault-recovery/v1` (services/agora/modules/vault/README.md "Key recovery"),
/// byte-exact with recovery_protocol.py and the web client (web/src/lib/crypto). Everything here runs on the phone:
/// the recovery key, its pieces and the vault key never go to Agora readable. Needs an external security review.
library;

import 'dart:convert';
import 'dart:typed_data';

import 'package:cryptography/cryptography.dart';

import '../api/json_http.dart' show Json, obj;
import 'vault_api.dart' show StoredBackup;
import 'vault_crypto.dart';
import 'vault_fingerprint.dart';
import 'vault_problem.dart';

const _v = 'agora-vault-recovery/v1';
const _crockford = '0123456789ABCDEFGHJKMNPQRSTVWXYZ';
const _keyChars = 52;
const _group = 4;

const minTrusted = 3;
const maxTrusted = 5;

/// Suggested number of approvals: 2 of 3, 3 of 4, 3 of 5.
int defaultThreshold(int n) => n ~/ 2 + 1;

Future<List<int>> _sha256(List<int> data) async => (await Sha256().hash(data)).bytes;

// ---------------------------------------------------------------- recovery key

String _b32(List<int> data, int chars) {
  final bits = data.fold(BigInt.zero, (n, b) => (n << 8) | BigInt.from(b)) << (chars * 5 - data.length * 8);
  final low = BigInt.from(31);
  return [for (var i = 0; i < chars; i++) _crockford[((bits >> (5 * (chars - 1 - i))) & low).toInt()]].join();
}

Future<String> _checksum(List<int> key) async =>
  _b32((await _sha256([...utf8.encode('$_v|checksum'), ...key])).sublist(0, 3), 5).substring(0, _group);

/// 14 groups of 4 characters; the last group is a checksum that catches typos.
Future<String> formatRecoveryKey(List<int> key) async {
  if (key.length != 32) throw ArgumentError('recovery key must be 32 bytes');
  final s = _b32(key, _keyChars) + await _checksum(key);
  return [for (var i = 0; i < s.length; i += _group) s.substring(i, i + _group)].join('-');
}

/// Forgiving reading: case, spaces, dashes and look-alike letters do not matter.
String plainKeyText(String text) => text.replaceAll(RegExp(r'[\s-]'), '').toUpperCase()
  .replaceAll(RegExp('[IL]'), '1').replaceAll('O', '0');

Future<Uint8List> parseRecoveryKey(String text) async {
  const bad = VaultProblem('That does not look like a recovery key.');
  final s = plainKeyText(text);
  if (s.length != _keyChars + _group || s.split('').any((c) => !_crockford.contains(c))) throw bad;
  var bits = s.substring(0, _keyChars).split('')
    .fold(BigInt.zero, (n, c) => (n << 5) | BigInt.from(_crockford.indexOf(c)));
  if ((bits & BigInt.from(15)) != BigInt.zero) throw bad;
  bits >>= 4;
  final key = Uint8List(32);
  for (var i = 31; i >= 0; i--) {
    key[i] = (bits & BigInt.from(255)).toInt();
    bits >>= 8;
  }
  if (await _checksum(key) != s.substring(_keyChars)) {
    throw const VaultProblem('The recovery key has a typo. Check it and try again.');
  }
  return key;
}

// ---------------------------------------------------------------- backup

Future<List<int>> _hkdf(List<int> key, String label) async =>
  (await Hkdf(hmac: Hmac.sha256(), outputLength: 32)
    .deriveKey(secretKey: SecretKey(key), nonce: utf8.encode(_v), info: utf8.encode('$_v|$label'))).extractBytes();

List<int> _backupAad(String userId) => utf8.encode('$_v|backup|$userId');

/// Lets the phone spot a wrong recovery key at once; it reveals nothing useful about the key.
Future<String> keyCheck(List<int> key) async => b64((await Hmac.sha256()
  .calculateMac(utf8.encode('$_v|key-check'), secretKey: SecretKey(await _hkdf(key, 'check')))).bytes);

/// Body for `PUT /vault/keys/me/backup`: [me] locked with the recovery [key] and bound to the member.
/// [created] and [nonce] are for tests only.
Future<Json> encryptBackup(List<int> key, String userId, VaultIdentity me, {String? created, List<int>? nonce}) async {
  final n = nonce ?? vaultRandom(12);
  final bundle = {'v': 1, 'created': created ?? DateTime.now().toUtc().toIso8601String(),
    'vault': {'private_key': b64(me.seed), 'public_key': me.publicKeyB64}};
  final ct = await sealBytes(await _hkdf(key, 'backup'), n, utf8.encode(jsonEncode(bundle)), _backupAad(userId));
  return {'version': 1, 'ciphertext': b64(ct), 'nonce': b64(n), 'key_check': await keyCheck(key)};
}

/// The vault key in [backup]. [userIds]: the Agora member id, and the sign-in id that backups made on the web before
/// 2026-12-25 were bound to.
Future<VaultIdentity> decryptBackup(List<int> key, Iterable<String> userIds, StoredBackup backup) async {
  if (await keyCheck(key) != backup.keyCheck) {
    throw const VaultProblem('That recovery key does not match your backup.');
  }
  for (final id in userIds.toSet()) {
    try {
      final clear = await openBytes(await _hkdf(key, 'backup'), unb64(backup.nonce), unb64(backup.ciphertext), _backupAad(id));
      final vault = obj(obj(jsonDecode(utf8.decode(clear)))['vault']);
      final me = await VaultIdentity.fromSeed(unb64(vault['private_key'] as String));
      if (me.publicKeyB64 == vault['public_key']) return me;
    } on Object {
      // Try the next id.
    }
  }
  throw const VaultProblem('The backup could not be opened. It is damaged, or it belongs to someone else.');
}

/// The `sub` of a sign-in token (see [decryptBackup]), or null.
String? signInIdOf(String? token) {
  final parts = token?.split('.') ?? const [];
  if (parts.length != 3) return null;
  try {
    final sub = obj(jsonDecode(utf8.decode(base64Url.decode(base64Url.normalize(parts[1])))))['sub'];
    return sub is String ? sub : null;
  } on FormatException {
    return null;
  }
}

// ---------------------------------------------------------------- secret sharing over GF(2^8), polynomial 0x11B

int gfMul(int a, int b) {
  var r = 0;
  while (b != 0) {
    if (b & 1 != 0) r ^= a;
    a = a & 0x80 != 0 ? ((a << 1) ^ 0x11b) & 0xff : a << 1;
    b >>= 1;
  }
  return r;
}

int gfInv(int a) {
  if (a == 0) throw ArgumentError('0 has no inverse');
  var r = 1;
  for (var i = 0; i < 254; i++) {
    r = gfMul(r, a); // a^254 = a^-1
  }
  return r;
}

/// [n] pieces of [secret], any [t] of which rebuild it. A piece is `[x, y...]`, x = 1..n. [rand] is for tests only.
List<Uint8List> splitSecret(List<int> secret, int n, int t, {List<int> Function(int n) rand = vaultRandom}) {
  if (t < 2 || t > n || n > 255) throw ArgumentError('need 2 <= t <= n <= 255');
  final coeffs = [for (final s in secret) [s, ...rand(t - 1)]];
  return [for (var x = 1; x <= n; x++)
    Uint8List.fromList([x, for (final c in coeffs) c.reversed.fold(0, (acc, k) => gfMul(acc, x) ^ k)])];
}

/// Rebuilds the secret (too few pieces give a wrong value, not an error: check it afterwards).
Uint8List combineSecret(List<List<int>> shares) {
  if (shares.length < 2) throw ArgumentError('need at least two pieces');
  final xs = [for (final s in shares) s.first];
  final len = shares.first.length;
  if (xs.toSet().length != xs.length || xs.any((x) => x < 1 || x > 255) || shares.any((s) => s.length != len)) {
    throw ArgumentError('pieces must differ and have the same length');
  }
  final basis = [for (final xj in xs) () {
    var num = 1, den = 1;
    for (final xm in xs) {
      if (xm == xj) continue;
      num = gfMul(num, xm);
      den = gfMul(den, xm ^ xj);
    }
    return gfMul(num, gfInv(den));
  }()];
  return Uint8List.fromList([for (var i = 1; i < len; i++)
    [for (final (j, s) in shares.indexed) gfMul(s[i], basis[j])].fold(0, (a, b) => a ^ b)]);
}

// ---------------------------------------------------------------- trusted contacts

/// The recovery [key] split for [contacts] (id, public key), each piece locked to that person's vault key.
Future<List<Json>> makeShareEnvelopes(List<int> key, String ownerId, int t, List<(String, String)> contacts,
    {List<int> Function(int n) rand = vaultRandom}) async {
  final check = await keyCheck(key);
  final shares = splitSecret(key, contacts.length, t, rand: rand);
  return [for (final (i, (id, publicKey)) in contacts.indexed) {
    'contact_id': id,
    'recipient_fingerprint': vaultFingerprint(publicKey),
    'envelope': await wrapKey(utf8.encode(jsonEncode({'v': 1, 'owner_id': ownerId, 'x': shares[i].first, 't': t,
      'y': b64(shares[i].sublist(1)), 'key_check': check})), publicKey),
  }];
}

typedef SharePiece = ({List<int> share, int t, String ownerId});

SharePiece readSharePiece(List<int> raw) {
  final p = obj(jsonDecode(utf8.decode(raw)));
  return (share: [p['x'] as int, ...unb64(p['y'] as String)], t: p['t'] as int, ownerId: p['owner_id'] as String);
}

/// Contact side: opens my piece with one of [mine] and locks it to the requester's temporary key, after checking
/// whose piece it is (a server must not get me to pass on somebody else's).
Future<Envelope> rewrapShare(Envelope myEnvelope, Iterable<VaultIdentity> mine, String tempPublicKey,
    String expectedOwnerId) async {
  Uint8List? raw;
  for (final id in mine) {
    try {
      raw = await unwrapKey(myEnvelope, id);
      break;
    } on Object {
      // Locked to another of my keys.
    }
  }
  if (raw == null) {
    throw const VaultProblem('Your piece is locked to a vault key that is not on this phone. Use the device that has it.');
  }
  if (readSharePiece(raw).ownerId != expectedOwnerId) {
    throw const VaultProblem('This piece belongs to someone else. Do not approve.');
  }
  return wrapKey(raw, tempPublicKey);
}

/// Requester side: opens the released pieces with the temporary key and rebuilds the recovery key. Every group of
/// pieces is tried against [check], so one damaged or false piece cannot block the honest ones.
Future<Uint8List> combineShares(List<Envelope> envelopes, VaultIdentity temp, Set<String> ownerIds, String check) async {
  final mine = <SharePiece>[];
  for (final e in envelopes) {
    try {
      final p = readSharePiece(await unwrapKey(e, temp));
      if (ownerIds.contains(p.ownerId)) mine.add(p);
    } on Object {
      // Not a piece this phone can use.
    }
  }
  if (mine.length <= maxTrusted) {
    for (var mask = 1; mask < 1 << mine.length; mask++) {
      final pick = [for (final (i, p) in mine.indexed) if (mask & (1 << i) != 0) p.share];
      if (pick.length < 2) continue;
      try {
        final key = combineSecret(pick);
        if (await keyCheck(key) == check) return key;
      } on ArgumentError {
        // Two pieces with the same number: try another group.
      }
    }
  }
  if (mine.length < 2 || mine.length < mine.first.t) throw const VaultProblem('There are not enough pieces yet.');
  throw const VaultProblem('The pieces do not fit your backup. Ask your contacts again, or use your recovery key.');
}

/// 25 digits both people compare by call or in person, so a swapped temporary key would be noticed.
Future<String> safetyCode(String tempPublicKey) async {
  final d = await _sha256([...utf8.encode('$_v|verify2'), ...unb64(tempPublicKey)]);
  return [for (var i = 0; i < 5; i++)
    (d.sublist(i * 5, i * 5 + 5).fold(0, (n, b) => n * 256 + b) % 100000).toString().padLeft(5, '0')].join(' ');
}
