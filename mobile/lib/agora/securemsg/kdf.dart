/// Passphrase to key for backup files: Argon2id (RFC 9106), 64 MiB, 3 passes, 1 lane, as the web client. The
/// parameters are stored in the file. The archive on this phone needs no passphrase: its key is in the keychain.
library;

import 'dart:isolate';
import 'dart:math' show min;
import 'dart:typed_data';

import 'package:cryptography/dart.dart' show DartArgon2id;
import 'package:cryptography/cryptography.dart' show SecretKey;
import 'package:unorm_dart/unorm_dart.dart' as unorm;

import '../api/json_http.dart' show Json;
import 'base.dart';

const minPassphrase = 12;
typedef KdfCost = ({int m, int t, int p});
const kdfCost = (m: 65536, t: 3, p: 1);

/// Limits on parameters read from a file: a crafted backup must not freeze the phone or ask for no work at all.
bool kdfOk(Object? k) {
  bool within(Object? v, int low, int high) => v is int && v >= low && v <= high;
  return k is Map && k['name'] == 'argon2id' && within(k['m'], 8, 262144) && within(k['t'], 1, 10) && within(k['p'], 1, 4)
    && k['salt'] is String && RegExp(r'^[A-Za-z0-9+/]{22,88}={0,2}$').hasMatch(k['salt'] as String);
}

Json newKdf(KdfCost cost) => {'name': 'argon2id', 'm': cost.m, 't': cost.t, 'p': cost.p, 'salt': b64e(randomBytes(16))};

/// The passphrase as typed on any keyboard gives the same key (accents compose the same way everywhere). Takes a
/// second or more, away from the screen's own thread.
Future<Uint8List> passphraseKey(String passphrase, Json kdf) async {
  if (!kdfOk(kdf)) throw const SecureError('bad_backup', 'This backup is damaged.');
  final m = kdf['m']! as int, t = kdf['t']! as int, p = kdf['p']! as int;
  final salt = b64d(kdf['salt']), secret = utf8Bytes(unorm.nfc(passphrase));
  return Isolate.run(() async => Uint8List.fromList(await (await DartArgon2id(memory: m, iterations: t, parallelism: p, hashLength: 32)
    .deriveKey(secretKey: SecretKey(secret), nonce: salt)).extractBytes()));
}

enum Strength { short, weak, fair, strong }

final _common = RegExp(r'^(password|passphrase|letmein|qwerty|iloveyou|welcome|dragon|monkey|agora|abc|123)', caseSensitive: false);

/// A rough guide, not a guarantee: length, distinct words, and variety.
/// One short piece over and over, with at most a few characters after it.
final _repeated = RegExp(r'^(.{1,4})\1+.{0,4}$');

Strength strengthOf(String p) {
  if (p.length < minPassphrase) return Strength.short;
  final low = p.toLowerCase();
  final words = low.split(RegExp(r'[^\p{L}\p{N}]+', unicode: true)).where((w) => w.length > 2).toSet().length;
  if (low.split('').toSet().length < 6 || _repeated.hasMatch(p) || (_common.hasMatch(p) && p.length < 24)) return Strength.weak;
  final classes = [r'\p{Ll}', r'\p{Lu}', r'\p{N}', r'[^\p{L}\p{N}]'].where((r) => RegExp(r, unicode: true).hasMatch(p)).length;
  if (words >= 5 || p.length >= 24 || (p.length >= 18 && classes >= 3)) return Strength.strong;
  return words >= 3 || classes >= 3 || p.length >= 18 ? Strength.fair : Strength.weak;
}

/// Six groups of four from an alphabet without look-alikes: about 118 random bits, readable enough to write down.
String suggestPassphrase() {
  const abc = 'abcdefghjkmnpqrstuvwxyz23456789'; // 31 letters
  final out = StringBuffer();
  while (out.length < 24) {
    for (final x in randomBytes(32)) {
      if (x < 248 && out.length < 24) out.write(abc[x % 31]);
    }
  }
  final s = '$out';
  return [for (var i = 0; i < 24; i += 4) s.substring(i, min(i + 4, 24))].join('-');
}
