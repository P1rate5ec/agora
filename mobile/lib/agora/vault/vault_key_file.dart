/// The key backup file (`agora-vault-key.json`), the same format the web client writes and reads
/// (web/src/lib/vault/crypto.ts exportIdentity/importIdentity): the vault key, locked with a passphrase
/// (PBKDF2-SHA256, then AES-256-GCM). It is how a member brings one key to the web and the phone.
library;

import 'dart:convert';
import 'dart:isolate';

import 'package:cryptography/cryptography.dart';

import '../api/json_http.dart' show Json, obj;
import 'vault_crypto.dart';
import 'vault_problem.dart';

const vaultKeyFileName = 'agora-vault-key.json';
/// For a passphrase that is being chosen; files saved with a shorter one still open.
const minPassphrase = 12;
const _iterations = 600000;
const _maxIterations = 10000000; // a damaged or hostile file must not keep the phone busy
final _aad = utf8.encode('agora-vault/v1|identity');

String _b64url(List<int> b) => base64Url.encode(b).replaceAll('=', '');
List<int> _unb64url(String s) => base64Url.decode(base64Url.normalize(s));

Future<List<int>> _passKey(String passphrase, List<int> salt, int iterations) async =>
  (await Pbkdf2(macAlgorithm: Hmac.sha256(), iterations: iterations, bits: 256)
    .deriveKey(secretKey: SecretKey(utf8.encode(passphrase)), nonce: salt)).extractBytes();

/// [text] as a key backup file, or a plain message when it is not one.
Json parseKeyFile(String text) {
  Object? v;
  try {
    v = jsonDecode(text);
  } on FormatException {
    v = null;
  }
  final w = obj(v);
  final n = w['iterations'];
  final ok = w['v'] == 1 && w['kdf'] == 'pbkdf2-sha256' && n is int && n > 0 && n <= _maxIterations
    && [w['salt'], w['nonce'], w['ct'], w['public_key']].every((x) => x is String && x.isNotEmpty);
  if (!ok) throw const VaultProblem('That file is not a vault key backup.');
  return w;
}

/// The key in [file] (from [parseKeyFile]). Takes some seconds: the passphrase check is slow on purpose.
Future<VaultIdentity> openKeyFile(Json file, String passphrase) async {
  final List<int> seed;
  try {
    seed = await Isolate.run(() async {
      final key = await _passKey(passphrase, unb64(file['salt'] as String), file['iterations'] as int);
      final clear = await openBytes(key, unb64(file['nonce'] as String), unb64(file['ct'] as String), _aad);
      return _unb64url(obj(jsonDecode(utf8.decode(clear)))['d'] as String);
    });
  } on Object {
    throw const VaultProblem('Wrong passphrase, or a damaged key file.');
  }
  final id = await VaultIdentity.fromSeed(seed);
  if (id.publicKeyB64 != file['public_key']) throw const VaultProblem('That key file is damaged.');
  return id;
}

/// The text of a key backup file for [id]. [iterations] is lowered in tests only.
Future<String> makeKeyFile(VaultIdentity id, String passphrase, {int iterations = _iterations}) async {
  if (passphrase.length < minPassphrase) {
    throw const VaultProblem('Use a passphrase of at least $minPassphrase characters.');
  }
  final jwk = jsonEncode({'crv': 'X25519', 'd': _b64url(id.seed), 'ext': true, 'key_ops': ['deriveBits'], 'kty': 'OKP',
    'x': _b64url(id.publicKey)});
  final pub = id.publicKeyB64;
  return Isolate.run(() async {
    final salt = vaultRandom(16);
    final nonce = vaultRandom(12);
    final ct = await sealBytes(await _passKey(passphrase, salt, iterations), nonce, utf8.encode(jwk), _aad);
    return const JsonEncoder.withIndent('  ').convert({'v': 1, 'kdf': 'pbkdf2-sha256', 'iterations': iterations,
      'salt': b64(salt), 'nonce': b64(nonce), 'ct': b64(ct), 'public_key': pub});
  });
}
