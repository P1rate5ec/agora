/// The light part: errors a member can act on, base64, ids and canonical JSON (web: lib/securemsg/base.ts).
library;

import 'dart:convert';
import 'dart:typed_data';

import 'package:crypto/crypto.dart' as h;

import 'openpgp/bytes.dart' show randomBytes;

export 'openpgp/bytes.dart' show PgpError, cat, hexOf, randomBytes, sameBytes, unhex;

/// A problem in plain language, always safe to show. [code] is one of the web client's codes (`keys_changed`,
/// `no_devices`, `device_removed`, `wrong_passphrase`, ...).
class SecureError implements Exception {
  const SecureError(this.code, this.message, {this.users = const []});

  final String code;
  final String message;

  /// The people it is about, when a choice depends on them.
  final List<String> users;

  @override
  String toString() => message;
}

/// A message that is not exactly what the format allows. Never shown: the caller counts it.
class BadMessage implements Exception {
  const BadMessage(this.why);

  final String why;

  @override
  String toString() => 'BadMessage: $why';
}

String b64e(List<int> b) => base64.encode(b);

/// One spelling only: standard alphabet, padded.
Uint8List b64d(Object? s) {
  if (s is String && s.length % 4 == 0 && RegExp(r'^[A-Za-z0-9+/]*={0,2}$').hasMatch(s)) {
    try {
      return base64.decode(s);
    } on FormatException { /* below */ }
  }
  throw const BadMessage('base64');
}

Uint8List utf8Bytes(String s) => Uint8List.fromList(utf8.encode(s));

/// 22 base64url characters from 16 random bytes: message and conversation ids.
String randomId() => base64Url.encode(randomBytes(16)).replaceAll('=', '');

/// The same text as the server's `json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=False)`.
String canonicalText(Object? v) {
  Object? walk(Object? x) => switch (x) {
    final List<Object?> l => [for (final e in l) walk(e)],
    final Map<Object?, Object?> m => {for (final k in m.keys.cast<String>().toList()..sort()) k: walk(m[k])},
    _ => x,
  };
  return jsonEncode(walk(v));
}

String sha256Hex(List<int> data) => h.sha256.convert(data).toString();

String listNames(List<String> names) => names.length < 2 ? names.join()
  : '${names.sublist(0, names.length - 1).join(', ')} and ${names.last}';
